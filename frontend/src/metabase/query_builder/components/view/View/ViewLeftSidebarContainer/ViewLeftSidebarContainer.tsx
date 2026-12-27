import { match } from "ts-pattern";

import type Question from "metabase-lib/v1/Question";
import type { Dataset } from "metabase-types/api";

import { ExplorePanel } from "../../ExplorePanel";
import { ChartSettingsSidebar } from "../../sidebars/ChartSettingsSidebar";
import { ChartTypeSidebar } from "../../sidebars/ChartTypeSidebar";

interface ViewLeftSidebarContainerProps {
  question: Question;
  result: Dataset;
  isShowingChartSettingsSidebar: boolean;
  isShowingChartTypeSidebar: boolean;
  isShowingSummarySidebar: boolean;
}

export const ViewLeftSidebarContainer = ({
  question,
  result,
  isShowingChartSettingsSidebar,
  isShowingChartTypeSidebar,
  isShowingSummarySidebar,
}: ViewLeftSidebarContainerProps) =>
  match({
    isShowingChartSettingsSidebar,
    isShowingChartTypeSidebar,
    isShowingSummarySidebar,
  })
    .with(
      {
        isShowingChartSettingsSidebar: true,
      },
      () => <ChartSettingsSidebar question={question} result={result} />,
    )
    .with(
      {
        isShowingChartTypeSidebar: true,
      },
      () => <ChartTypeSidebar question={question} result={result} />,
    )
    .with(
      {
        isShowingSummarySidebar: true,
      },
      () => <ExplorePanel question={question} result={result} />,
    )
    .otherwise(() => null);
