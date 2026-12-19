// Every icon-only button must carry an accessibility label.
import { render } from "@testing-library/react-native";
import { Check } from "lucide-react-native";

import { IconButton } from "../src/ui";

test("IconButton always has a role and a label", async () => {
  const { getByLabelText } = await render(<IconButton icon={Check} label="Send" />);
  expect(getByLabelText("Send").props.accessibilityRole).toBe("button");
});
