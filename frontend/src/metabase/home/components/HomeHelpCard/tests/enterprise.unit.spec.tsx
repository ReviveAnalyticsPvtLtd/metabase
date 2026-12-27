import { screen } from "__support__/ui";

import type { SetupOpts } from "./setup";
import { setup as baseSetup } from "./setup";

function setup(opts: SetupOpts = {}) {
  return baseSetup({ ...opts });
}

describe("HomeHelpCard (EE without token)", () => {
  it("should show NubrixAI despite customizing the application name", () => {
    setup({ applicationName: "My app analytics" });
    expect(screen.getByText("NubrixAI tips")).toBeInTheDocument();
  });

  it("should render help link when `show-metabase-links: true`", () => {
    setup({ showMetabaseLinks: true });
    expect(screen.getByText("NubrixAI tips")).toBeInTheDocument();
  });

  it("should render help link when `show-metabase-links: false`", () => {
    setup({ showMetabaseLinks: false });
    expect(screen.getByText("NubrixAI tips")).toBeInTheDocument();
  });
});
