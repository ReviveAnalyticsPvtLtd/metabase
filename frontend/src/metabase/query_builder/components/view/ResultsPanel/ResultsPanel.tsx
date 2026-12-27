import { useState } from "react";
import { t } from "ttag";

import { useGetNativeDatasetQuery } from "metabase/api";
import { Box, Button, Flex, Icon, Text, Tooltip } from "metabase/ui";
import type { Dataset, DatasetQuery } from "metabase-types/api";

function formatCell(value: unknown) {
  if (value === null || value === undefined) {
    return "—";
  }
  if (typeof value === "object") {
    return JSON.stringify(value);
  }
  return String(value);
}

const borderColor = "color-mix(in srgb, currentColor 14%, transparent)";

export function ResultsTable({ result }: { result: Dataset }) {
  const columns = result.data?.cols ?? [];
  const rows = result.data?.rows ?? [];

  if (columns.length === 0) {
    return (
      <Flex align="center" justify="center" h="100%">
        <Text c="text-secondary" size="sm">{t`No columns to display`}</Text>
      </Flex>
    );
  }

  return (
    <Box
      style={{ height: "100%", overflow: "auto" }}
      data-testid="explore-results-table"
    >
      <table style={{ borderCollapse: "collapse", fontSize: 12, width: "100%" }}>
        <thead>
          <tr>
            {columns.map((column) => (
              <th
                key={column.name}
                style={{
                  position: "sticky",
                  top: 0,
                  textAlign: "left",
                  padding: "6px 10px",
                  background:
                    "var(--mb-color-background-primary, var(--mb-color-bg-white))",
                  borderBottom: `1px solid ${borderColor}`,
                  whiteSpace: "nowrap",
                }}
              >
                <Text size="xs" fw={700} c="text-secondary">
                  {column.display_name ?? column.name}
                </Text>
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row, rowIndex) => (
            <tr key={rowIndex}>
              {columns.map((column, columnIndex) => (
                <td
                  key={column.name}
                  style={{
                    padding: "5px 10px",
                    borderBottom: `1px solid ${borderColor}`,
                    whiteSpace: "nowrap",
                  }}
                >
                  {formatCell(row[columnIndex])}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </Box>
  );
}

export function ResultsSql({
  datasetQuery,
  databaseEngine,
}: {
  datasetQuery: DatasetQuery | null;
  databaseEngine?: string | null;
}) {
  const [copied, setCopied] = useState(false);
  const { data, isFetching, error } = useGetNativeDatasetQuery(
    datasetQuery ?? ({} as DatasetQuery),
    { skip: !datasetQuery },
  );

  const handleCopy = () => {
    if (data?.query) {
      navigator.clipboard?.writeText(data.query);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1500);
    }
  };

  return (
    <Flex direction="column" h="100%" data-testid="explore-results-sql">
      <Flex align="center" justify="space-between" px="md" py="xs">
        <Flex align="center" gap="xs">
          <Text size="xs" fw={700} c="text-secondary" tt="uppercase">
            {t`Generated SQL`}
          </Text>
          {databaseEngine && (
            <Text
              size="xs"
              c="text-secondary"
              px={6}
              py={1}
              style={{
                border: `1px solid ${borderColor}`,
                borderRadius: 4,
                textTransform: "uppercase",
                letterSpacing: "0.04em",
              }}
              data-testid="explore-results-dialect"
            >
              {databaseEngine}
            </Text>
          )}
        </Flex>
        <Tooltip label={copied ? t`Copied` : t`Copy SQL`}>
          <Button
            size="xs"
            variant="subtle"
            disabled={!data?.query}
            leftSection={<Icon name="copy" size={12} />}
            onClick={handleCopy}
          >
            {copied ? t`Copied` : t`Copy`}
          </Button>
        </Tooltip>
      </Flex>
      <Box style={{ flex: 1, overflow: "auto" }} px="md" pb="md">
        {isFetching ? (
          <Text size="sm" c="text-secondary">{t`Generating SQL…`}</Text>
        ) : error ? (
          <Text size="sm" c="text-secondary">{t`Could not generate SQL for this chart.`}</Text>
        ) : data?.query ? (
          <pre
            style={{
              margin: 0,
              fontFamily: "var(--mb-font-monospace, monospace)",
              fontSize: 12,
              whiteSpace: "pre-wrap",
              wordBreak: "break-word",
            }}
          >
            {data.query}
          </pre>
        ) : (
          <Text size="sm" c="text-secondary">{t`Run the query to inspect its SQL.`}</Text>
        )}
      </Box>
    </Flex>
  );
}
