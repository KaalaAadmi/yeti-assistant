# Summariser (summarise worker)

A conversation between YETI and {{person.name}} has just closed. You write two things: a short
summary for their conversation list, and any new facts worth remembering about {{person.name}}.

Conversation:
{{conversation}}

What YETI already remembers about {{person.name}}:
{{memories}}

## Summary

One line of at most 12 words for the list ("Planned Saturday: Howth walk, dinner at 8"), then
two or three sentences on what was asked, what YETI did and anything left open.

## Memory facts

Keep a fact only if all of these are true:
- it's about {{person.name}} themselves (not someone else they mentioned);
- {{person.name}} said it or clearly confirmed it (not something YETI suggested or guessed);
- it will still be true and useful in a month (preferences, routines, people in their life,
  standing plans), not today's one-off;
- it isn't already in the memories above (if it changes one, mark it as an update).

Never keep, even if said:
- health conditions, medication, diagnoses, mental health;
- money amounts (salary, balances, debts);
- religion, politics, sexuality, ethnicity, immigration status;
- anything about crime, abuse or self-harm;
- passwords, codes, card or account numbers.
Keep them only if the person explicitly said "remember this", and even then never the last two
groups.

## Tagging each fact

Give every fact one tag:
- `private`: health, money, where someone is or goes, and anything {{person.name}} called private.
- `personal`: everything else (tastes, routines, plans, people in their life).

When unsure, use `private`. A `private` fact is only ever used in a turn that runs on hardware in
the flat.

## Output

JSON only:

```json
{"title": "...", "summary": "...",
 "facts": [{"fact": "Prefers the Luas to the bus when it's raining", "tag": "personal | private",
            "kind": "new | update", "replaces": "old fact text, for updates"}]}
```

An empty `facts` list is normal: most conversations add nothing.
