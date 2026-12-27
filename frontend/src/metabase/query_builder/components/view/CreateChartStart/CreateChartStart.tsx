import { useCallback, useMemo, useState } from "react";
import { t } from "ttag";

import { selectTableQueryMetadata } from "metabase/api";
import { DataPickerModal } from "metabase/common/components/Pickers";
import { selectMetadataProvider } from "metabase/metadata-store";
import { useDispatch, useStore } from "metabase/redux";
import { editSummary } from "metabase/redux/query-builder";
import { fetchTableMetadata } from "metabase/redux/tables";
import { Box, Button, Flex, Icon, Paper, Stack, Text, Title } from "metabase/ui";
import { checkNotNull } from "metabase/utils/types";
import { visualizations } from "metabase/viz-core";
import * as Lib from "metabase-lib";
import type Question from "metabase-lib/v1/Question";
import type { TableId, VisualizationDisplay } from "metabase-types/api";

import { setQueryBuilderMode, updateQuestion } from "../../../actions";
import { ChartTypeList } from "../../chart-type-selector";

// Generic chart families offered before any data is picked. These are product
// options from Metabase's own visualization registry, not user data.
const STARTING_CHART_TYPES: VisualizationDisplay[] = [
  "bar",
  "line",
  "area",
  "combo",
  "row",
  "pie",
  "scalar",
  "table",
  "map",
  "funnel",
];

// Display types that can only show a single aggregate value; these get a
// default count measure so the user immediately sees a real result. Chart
// types that need dimensions keep the raw rows and let the user pick a measure
// and group from the Explore panel.
const AUTO_COUNT_DISPLAYS: VisualizationDisplay[] = [
  "scalar",
  "gauge",
  "progress",
];

type CreateChartStartProps = {
  question: Question;
};

/**
 * The first step of building a chart: choose the chart type, then choose the
 * data. All data choices come from Metabase metadata (databases, tables,
 * datasets and saved charts) and the chosen source is used to build a real
 * query with the normal Metabase query engine.
 */
export function CreateChartStart({ question }: CreateChartStartProps) {
  const dispatch = useDispatch();
  const store = useStore();

  const [display, setDisplay] = useState<VisualizationDisplay>(() =>
    question.display() === "table" ? "bar" : question.display(),
  );
  const [isPickerOpen, setIsPickerOpen] = useState(false);
  const [isLoading, setIsLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const chartTypes = useMemo(
    () =>
      STARTING_CHART_TYPES.filter(
        (type) => visualizations.has(type) && !visualizations.get(type)?.hidden,
      ),
    [],
  );

  const handlePickData = useCallback(
    async (tableId: TableId) => {
      setIsPickerOpen(false);
      setIsLoading(true);
      setError(null);

      try {
        await dispatch(fetchTableMetadata({ id: tableId }));
        const state = store.getState();
        const { data: tableMetadata } = selectTableQueryMetadata({
          id: tableId,
        })(state);
        const databaseId = checkNotNull(tableMetadata).db_id;
        const metadataProvider = selectMetadataProvider(state, databaseId);
        const table = Lib.tableOrCardMetadata(metadataProvider, tableId);

        if (!table) {
          setError(t`We could not read that data source. Please try another one.`);
          return;
        }

        let query = Lib.queryFromTableOrCardMetadata(metadataProvider, table);

        const shouldAggregate =
          AUTO_COUNT_DISPLAYS.includes(display) &&
          Lib.aggregations(query, -1).length === 0;

        if (shouldAggregate) {
          query = Lib.aggregateByCount(query, -1);
        }

        const nextQuestion = question.setQuery(query).setDisplay(display);
        dispatch(setQueryBuilderMode("view"));
        dispatch(editSummary());
        await dispatch(updateQuestion(nextQuestion, { run: true }));
      } catch (caught) {
        setError(
          caught instanceof Error
            ? caught.message
            : t`Something went wrong while loading that data source.`,
        );
      } finally {
        setIsLoading(false);
      }
    },
    [dispatch, display, question, store],
  );

  return (
    <Box
      style={{
        flex: 1,
        overflowY: "auto",
        background: "var(--mb-color-background_page-primary)",
      }}
      data-testid="create-chart-start"
    >
      <Box maw={960} mx="auto" px="xl" py="xl">
        <Text size="xs" tt="uppercase" fw={700} c="text-secondary">
          {t`New chart`}
        </Text>
        <Title order={2} mt={4}>
          {t`Create a chart`}
        </Title>
        <Text c="text-secondary" mt={6}>
          {t`Pick a chart type first, then choose the data to explore.`}
        </Text>

        <Stack gap="xs" mt="xl">
          <Title order={5}>{t`1. Chart type`}</Title>
          <Text size="sm" c="text-secondary">
            {t`You can change this at any time while building the chart.`}
          </Text>
          <Box mt="sm" data-testid="create-chart-types">
            <ChartTypeList
              visualizationList={chartTypes}
              selectedVisualization={display}
              onSelectVisualization={setDisplay}
            />
          </Box>
        </Stack>

        <Stack gap="xs" mt="xl">
          <Title order={5}>{t`2. Data`}</Title>
          <Text size="sm" c="text-secondary">
            {t`Choose a table, a dataset, or a saved chart.`}
          </Text>
          <Paper withBorder p="lg" mt="sm" radius="md">
            <Flex align="center" justify="space-between" gap="lg" wrap="wrap">
              <Box>
                <Text fw={600}>{t`Starting data`}</Text>
                <Text size="sm" c="text-secondary" mt={2}>
                  {t`Databases, tables, datasets and saved charts available to you.`}
                </Text>
              </Box>
              <Button
                leftSection={<Icon name="table" />}
                loading={isLoading}
                onClick={() => setIsPickerOpen(true)}
                data-testid="create-chart-choose-data"
              >
                {t`Choose data`}
              </Button>
            </Flex>
            {error && (
              <Text size="sm" mt="md" style={{ color: "var(--mb-color-error)" }}>
                {error}
              </Text>
            )}
          </Paper>
        </Stack>
      </Box>

      {isPickerOpen && (
        <DataPickerModal
          title={t`Pick your starting data`}
          onChange={handlePickData}
          onClose={() => setIsPickerOpen(false)}
        />
      )}
    </Box>
  );
}
