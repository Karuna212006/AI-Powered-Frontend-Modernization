import { Clock } from "lucide-react";
import { Badge } from "@/components/ui/Badge";
import { Card, CardContent } from "@/components/ui/Card";

interface ModuleRoadmapPageProps {
  title: string;
  phase: string;
  summary: string;
  requirements: string[];
}

export function ModuleRoadmapPage({ title, phase, summary, requirements }: ModuleRoadmapPageProps) {
  return (
    <div className="space-y-4">
      <div className="flex items-center gap-3">
        <h1 className="text-xl font-semibold tracking-tight text-ink">{title}</h1>
        <Badge tone="warning" className="font-mono">
          {phase} — Not Yet Enabled
        </Badge>
      </div>

      <Card>
        <CardContent className="space-y-4 pt-5">
          <div className="flex items-start gap-3">
            <Clock className="mt-0.5 h-5 w-5 text-ink-muted" aria-hidden="true" />
            <div>
              <p className="text-sm font-medium text-ink">
                This module is intentionally marked unavailable until {phase} is implemented and verified.
              </p>
              <p className="mt-1 text-sm text-ink-muted">{summary}</p>
            </div>
          </div>

          <div className="rounded-md border border-border bg-surface-subtle p-4">
            <p className="text-xs font-semibold uppercase tracking-wide text-ink-muted">
              Planned Capabilities
            </p>
            <ul className="mt-2 list-disc space-y-1 pl-5 text-sm text-ink">
              {requirements.map((item) => (
                <li key={item}>{item}</li>
              ))}
            </ul>
          </div>
        </CardContent>
      </Card>
    </div>
  );
}
