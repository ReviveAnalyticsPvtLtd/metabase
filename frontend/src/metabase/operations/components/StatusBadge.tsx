import { Badge, Group, Icon } from "metabase/ui";
import type { IconName } from "metabase-types/api";

interface StatusConfig {
  color: "positive" | "warning" | "negative" | "neutral";
  icon: IconName;
  label: string;
}

const STATUS_MAP: Record<string, StatusConfig> = {
  "Fully covered": {
    color: "positive",
    icon: "check",
    label: "Fully covered",
  },
  "Partially covered": {
    color: "warning",
    icon: "warning",
    label: "Partially covered",
  },
  "Needs attention": {
    color: "negative",
    icon: "warning",
    label: "Needs attention",
  },
  "No allocation": {
    color: "negative",
    icon: "close",
    label: "Needs attention",
  },
  "Not planned": {
    color: "neutral",
    icon: "clock",
    label: "Not planned",
  },
  "Outside current horizon": {
    color: "neutral",
    icon: "info",
    label: "Outside current horizon",
  },
  "Data unavailable": {
    color: "neutral",
    icon: "info",
    label: "Data unavailable",
  },
};

export function StatusBadge({ status }: { status?: string | null }) {
  const config = STATUS_MAP[status || ""] ?? {
    color: "neutral" as const,
    icon: "info" as const,
    label: status || "Unknown",
  };

  return (
    <Badge size="sm" radius="sm" color={config.color} variant="light">
      <Group gap={4} wrap="nowrap">
        <Icon name={config.icon} size={12} />
        <span>{config.label}</span>
      </Group>
    </Badge>
  );
}
