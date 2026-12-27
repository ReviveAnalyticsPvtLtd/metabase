import { screen } from "__support__/ui";

import { setup } from "./setup";

describe("HomeHelpCard (OSS)", () => {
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
