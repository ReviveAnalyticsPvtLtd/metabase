import { useMemo, useState } from "react";
import { t } from "ttag";

import { MultiStageFilterPicker } from "metabase/querying/filters/components/FilterPicker/MultiStageFilterPicker";
import { useDispatch } from "metabase/redux";
import {
  ActionIcon,
  Box,
  Button,
  Divider,
  Flex,
  Icon,
  NumberInput,
  Popover,
  Stack,
  Text,
  Title,
  Tooltip,
} from "metabase/ui";
import { getSensibleVisualizations } from "metabase/viz-core";
import * as Lib from "metabase-lib";
import type Question from "metabase-lib/v1/Question";
import type { Dataset } from "metabase-types/api";

import { setQueryBuilderMode, updateQuestion } from "../../../actions";
import { useDefaultQueryAggregation } from "../../../hooks/use-default-query-aggregation";
import {
  ChartTypeList,
  useQuestionVisualizationState,
} from "../../chart-type-selector";
import {
  SummarizeAggregationItemList,
  SummarizeBreakoutColumnList,
} from "../sidebars/SummarizeSidebar/SummarizeContent";

type ExplorePanelProps = {
  question: Question;
  result: Dataset | null;
};

const borderColor = "color-mix(in srgb, currentColor 14%, transparent)";

function Section({
  title,
  description,
  children,
}: {
  title: string;
  description?: string;
  children: React.ReactNode;
}) {
  return (
    <section>
      <Title order={5}>{title}</Title>
      {description && (
        <Text size="xs" c="text-secondary" mt={2}>
          {description}
        </Text>
      )}
      <Box mt="sm">{children}</Box>
    </section>
  );
}

/**
 * One place to build a chart: pick the chart type, then the measure, group,
 * filters and row limit. Every option is derived from the question's own
 * dataset and metadata; nothing here assumes a particular database, schema or
 * field.
 */
export function ExplorePanel({ question, result }: ExplorePanelProps) {
  const dispatch = useDispatch();
  const [isFilterOpen, setIsFilterOpen] = useState(false);

  const query = question.query();
  const stageIndex = -1;

  const runQuery = (nextQuery: Lib.Query) => {
    dispatch(
      updateQuestion(question.setQuery(nextQuery), {
        run: true,
        shouldUpdateUrl: false,
      }),
    );
  };

  const {
    query: summarizableQuery,
    onUpdateQuery,
    onAggregationChange,
    hasAggregations,
  } = useDefaultQueryAggregation({
    query,
    onQueryChange: runQuery,
    stageIndex,
  });

  const { selectedVisualization, updateQuestionVisualization } =
    useQuestionVisualizationState({
      question,
      onUpdateQuestion: (nextQuestion) =>
        dispatch(updateQuestion(nextQuestion, { run: true })),
    });

  const sensibleVisualizations = result
    ? getSensibleVisualizations({ result }).sensibleVisualizations
    : [];

  // Keep the chart type the user started with visible even before the result
  // makes it "sensible", so their choice is never silently lost.
  const chartTypeOptions = useMemo(() => {
    const options = [...sensibleVisualizations];
    if (selectedVisualization && !options.includes(selectedVisualization)) {
      options.unshift(selectedVisualization);
    }
    return options.slice(0, 8);
  }, [sensibleVisualizations, selectedVisualization]);

  const limit = Lib.currentLimit(query, stageIndex);

  const joins = useMemo(
    () => Lib.joins(query, stageIndex),
    [query, stageIndex],
  );

  const handleLimitChange = (value: string | number) => {
    const nextLimit = typeof value === "number" ? value : Number(value);
    if (!Number.isInteger(nextLimit) || nextLimit < 1) {
      return;
    }
    runQuery(Lib.limit(query, stageIndex, nextLimit));
  };

  return (
    <Flex direction="column" h="100%" data-testid="explore-panel">
      <Box px="lg" pt="lg" pb="md">
        <Text size="xs" tt="uppercase" fw={700} c="text-secondary">
          {t`Explore`}
        </Text>
        <Title order={4} mt={4}>
          {question.displayName()}
        </Title>
        <Button
          mt="sm"
          size="sm"
          variant="default"
          leftSection={<Icon name="table" size={14} />}
          onClick={() => dispatch(setQueryBuilderMode("notebook"))}
        >
          {t`Change data`}
        </Button>
      </Box>
      <Divider />
      <Box style={{ flex: 1, overflowY: "auto" }} px="lg" py="md">
        <Stack gap="lg">
          {chartTypeOptions.length > 0 && (
            <Section
              title={t`Chart`}
              description={t`How should the answer be shown?`}
            >
              <ChartTypeList
                visualizationList={chartTypeOptions}
                selectedVisualization={selectedVisualization}
                onSelectVisualization={updateQuestionVisualization}
              />
            </Section>
          )}

          <Section
            title={t`Measure`}
            description={t`What should we calculate?`}
          >
            <SummarizeAggregationItemList
              query={summarizableQuery}
              onQueryChange={onAggregationChange}
              stageIndex={stageIndex}
              gap="xs"
            />
          </Section>

          {hasAggregations && (
            <section>
              <Box style={{ maxHeight: 300, overflowY: "auto" }}>
                <SummarizeBreakoutColumnList
                  query={summarizableQuery}
                  onQueryChange={onUpdateQuery}
                  stageIndex={stageIndex}
                />
              </Box>
            </section>
          )}

          <Section title={t`Joins`}>
            <Stack gap="xs">
              {joins.map((join, index) => {
                const joinedThing = Lib.joinedThing(query, join);
                const label = joinedThing
                  ? Lib.displayInfo(query, stageIndex, joinedThing).displayName
                  : t`Joined table`;

                return (
                  <Flex
                    key={index}
                    align="center"
                    gap="sm"
                    px="sm"
                    py={6}
                    style={{
                      border: `1px solid ${borderColor}`,
                      borderRadius: 6,
                    }}
                    data-testid="explore-join-item"
                  >
                    <Icon name="join_left_outer" size={14} />
                    <Text size="sm" style={{ flex: 1 }} truncate>
                      {label}
                    </Text>
                    <Tooltip label={t`Remove join`}>
                      <ActionIcon
                        size="sm"
                        aria-label={t`Remove join`}
                        onClick={() =>
                          runQuery(
                            Lib.removeClause(query, stageIndex, join),
                          )
                        }
                      >
                        <Icon name="close" size={12} />
                      </ActionIcon>
                    </Tooltip>
                  </Flex>
                );
              })}
              <Button
                size="sm"
                variant="default"
                leftSection={<Icon name="join_left_outer" size={14} />}
                onClick={() => dispatch(setQueryBuilderMode("notebook"))}
              >
                {joins.length > 0 ? t`Edit joins` : t`Add join`}
              </Button>
            </Stack>
          </Section>

          <Section title={t`Filters`}>
            <Popover
              opened={isFilterOpen}
              position="bottom-start"
              onDismiss={() => setIsFilterOpen(false)}
            >
              <Popover.Target>
                <Button
                  size="sm"
                  variant="default"
                  leftSection={<Icon name="filter" size={14} />}
                  onClick={() => setIsFilterOpen((open) => !open)}
                >
                  {t`Add filter`}
                </Button>
              </Popover.Target>
              <Popover.Dropdown>
                <MultiStageFilterPicker
                  query={query}
                  canAppendStage={question.display() !== "pivot"}
                  onChange={(nextQuery, opts) => {
                    dispatch(
                      updateQuestion(question.setQuery(nextQuery), {
                        run: opts.run,
                        shouldUpdateUrl: true,
                      }),
                    );
                  }}
                  onClose={() => setIsFilterOpen(false)}
                />
              </Popover.Dropdown>
            </Popover>
          </Section>

          <Section title={t`Rows`} description={t`Limit how many rows to return.`}>
            <NumberInput
              maw={160}
              min={1}
              value={limit ?? ""}
              placeholder={t`All rows`}
              aria-label={t`Row limit`}
              onChange={handleLimitChange}
            />
          </Section>
        </Stack>
      </Box>
    </Flex>
  );
}
