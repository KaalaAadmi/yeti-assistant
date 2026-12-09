from uuid import uuid4

import pytest

from yeti import policy
from yeti.auth import User
from yeti.connectors.base import Risk
from yeti.policy import Call, Decision

OWNER = User(uuid4(), "Arnav", "owner")
PARTNER = User(uuid4(), "Priya", "partner")
FLATMATE = User(uuid4(), "Marco", "flatmate")
GUEST = User(None, "Jess", "guest")

LIGHTS = Call("home-assistant", "HassTurnOn", {"name": "lights"})
HOMELAB = Call("homelab-ops", "restart_service", {"name": "jellyfin"})


@pytest.mark.parametrize("user", [OWNER, PARTNER, FLATMATE])
def test_house_people_may_control_the_home(user):
    assert policy.decide(user, LIGHTS, policy.risk_of(LIGHTS)) == Decision("allow")


def test_a_guest_gets_no_tools():
    assert policy.decide(GUEST, LIGHTS, Risk.WRITE).verdict == "deny"
    assert not policy.may_use("guest", "home-assistant")


@pytest.mark.parametrize("user", [PARTNER, FLATMATE, GUEST])
def test_owner_only_servers_are_denied_to_everyone_else(user):
    assert policy.decide(user, HOMELAB, Risk.WRITE) == Decision("deny", reason=policy.NOT_ALLOWED)
    assert policy.decide(OWNER, HOMELAB, Risk.WRITE) == Decision("allow")


@pytest.mark.parametrize("user", [OWNER, PARTNER, FLATMATE, GUEST])
def test_forbidden_is_denied_to_everyone_including_the_owner(user):
    call = Call("tesla", "unlock")
    assert policy.risk_of(call) == Risk.FORBIDDEN
    assert policy.decide(user, call, Risk.FORBIDDEN) == Decision("deny", reason=policy.NEVER)


def test_a_sensitive_call_asks_the_owner_of_that_data():
    ask = policy.decide(FLATMATE, LIGHTS, Risk.SENSITIVE)
    assert ask == Decision("ask", category="shared_house", area="house_devices")
    assert policy.decide(OWNER, Call("email", "send_email"), Risk.SENSITIVE).category == "homelab"
    assert policy.category_of("something-new") == "homelab"


def test_web_is_read_only_for_the_house_and_its_category_is_a_real_one():
    search, fetch = Call("web", "web_search"), Call("web", "web_fetch")
    assert policy.risk_of(search) == policy.risk_of(fetch) == Risk.READ
    for user in (OWNER, PARTNER, FLATMATE):  # partners and flatmates keep web search
        assert policy.may_use(user.role, "web")
        assert policy.decide(user, search, Risk.READ) == Decision("allow")
    assert policy.decide(GUEST, search, Risk.READ).verdict == "deny"
    # `public` is a data class. An approval category is one of five, and web is Arnav's (homelab).
    assert "public" not in policy.CATEGORIES
    assert set(policy.SERVER_CATEGORY.values()) <= set(policy.CATEGORIES)
    assert policy.category_of("web") == "homelab"


def test_sensitive_still_checks_the_role_first():
    assert policy.decide(GUEST, LIGHTS, Risk.SENSITIVE).verdict == "deny"


def test_reads_and_writes_are_told_apart_by_name_only():
    assert policy.risk_of(Call("home-assistant", "GetLiveContext")) == Risk.READ
    assert policy.risk_of(LIGHTS) == Risk.WRITE


def test_the_approver_is_the_data_owner_not_the_asker():
    assert policy.approver_of(FLATMATE, OWNER, "shared_house") == OWNER
    assert policy.approver_of(FLATMATE, OWNER, "own") == FLATMATE


def rules(user, **kw):
    base = dict(
        approver=OWNER.id,
        requested_by=FLATMATE.id,
        category="shared_house",
        area="house_devices",
        grants=set(),
    )
    return policy.can_decide(user, **{**base, **kw})


def test_who_may_decide():
    assert rules(OWNER)
    assert not rules(FLATMATE)  # the asker never approves what is not theirs
    assert not rules(PARTNER)
    assert rules(PARTNER, grants={"house_devices"})
    assert not rules(PARTNER, grants={"shared_calendar"})  # a grant covers one area only
    assert not rules(PARTNER, grants={"homelab"})
    assert not rules(PARTNER, grants={"shared_house"})  # a category is not an area
    own_ask = rules(PARTNER, grants={"house_devices"}, requested_by=PARTNER.id)
    assert not own_ask
    assert not rules(GUEST, approver=None)
    assert not rules(PARTNER, category="arnav", area="arnav", grants={"arnav"})  # not grantable
    assert not rules(PARTNER, category="homelab", area="homelab", grants={"homelab"})
    assert rules(FLATMATE, approver=FLATMATE.id, category="own")
