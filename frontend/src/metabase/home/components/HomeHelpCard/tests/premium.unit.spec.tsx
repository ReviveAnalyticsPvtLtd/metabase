import { screen } from "__support__/ui";

import type { SetupOpts } from "./setup";
import { setup as baseSetup } from "./setup";

function setup(opts: SetupOpts = {}) {
  return baseSetup({
    ...opts,
    tokenFeatures: { whitelabel: true },
    enterprisePlugins: ["whitelabel"],
  });
}

describe("HomeHelpCard (EE with token)", () => {
  it("should show the customized application name", () => {
    setup({ applicationName: "My app analytics" });
    expect(screen.getByText("My app analytics tips")).toBeInTheDocument();
  });

  it("should render help link when `show-metabase-links: true`", () => {
    setup({ showMetabaseLinks: true });
    expect(screen.getByText("NubrixAI tips")).toBeInTheDocument();
  });

  it("should not render help link when `show-metabase-links: false`", () => {
    setup({ showMetabaseLinks: false });
    expect(screen.queryByText("NubrixAI tips")).not.toBeInTheDocument();
  });
});
