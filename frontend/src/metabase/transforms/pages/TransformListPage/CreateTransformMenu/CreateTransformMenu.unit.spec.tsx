import userEvent from "@testing-library/user-event";

import { mockSettings } from "__support__/settings";
import { screen } from "__support__/ui";
import { Metabot } from "metabase/metabot/components/Metabot";
import { getMetabotInitialState } from "metabase/metabot/state/reducer-utils";
import {
  assertVisible as assertMetabotVisible,
  input as metabotInput,
  setup as setupMetabot,
} from "metabase/metabot/tests/utils";

import { CreateTransformMenu } from "./CreateTransformMenu";

function setup({
  isMetabotEnabled = true,
}: { isMetabotEnabled?: boolean } = {}) {
  return setupMetabot({
    ui: (
      <>
        <CreateTransformMenu />
        <Metabot />
      </>
    ),
    metabotInitialState: getMetabotInitialState(),
    storeInitialState: {
      settings: mockSettings({
        "metabot-enabled?": isMetabotEnabled,
        "llm-metabot-configured?": true,
      }),
    },
  });
}

async function openMenu() {
  await userEvent.click(
    await screen.findByRole("button", { name: "Create a transform" }),
  );
}

describe("CreateTransformMenu", () => {
  it("shows the Nubrix Bot item as the first option when Nubrix Bot is available", async () => {
    setup({ isMetabotEnabled: true });
    await openMenu();

    const items = await screen.findAllByRole("menuitem");
    expect(items[0]).toHaveTextContent("Nubrix Bot");
  });

  it("hides the Nubrix Bot item when Nubrix Bot is disabled", async () => {
    setup({ isMetabotEnabled: false });
    await openMenu();

    expect(await screen.findByText("SQL query")).toBeInTheDocument();
    expect(screen.queryByText("Nubrix Bot")).not.toBeInTheDocument();
  });

  it("opens Nubrix Bot with a pre-seeded prompt when the Nubrix Bot item is clicked", async () => {
    setup({ isMetabotEnabled: true });
    await openMenu();

    await userEvent.click(await screen.findByText("Nubrix Bot"));

    await assertMetabotVisible();
    expect(await metabotInput()).toHaveTextContent("Create a transform that");
  });
});
