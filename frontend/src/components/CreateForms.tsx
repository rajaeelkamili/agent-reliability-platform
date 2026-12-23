import { useState, type FormEvent, type ReactNode } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, apiList } from "../lib/api";
import { Button, Drawer } from "./ui";

function Field({ label, hint, children }: { label: string; hint?: string; children: ReactNode }) {
  return (
    <label className="block">
      <span className="text-sm font-medium text-ink-700">{label}</span>
      <span className="mt-1.5 block">{children}</span>
      {hint && <span className="mt-1 block text-xs text-ink-400">{hint}</span>}
    </label>
  );
}

function CreateDrawer({
  title,
  path,
  invalidate,
  submitLabel,
  toPayload,
  onClose,
  onCreated,
  children,
}: {
  title: string;
  path: string;
  invalidate: string;
  submitLabel: string;
  toPayload: (form: FormData) => Record<string, unknown>;
  onClose: () => void;
  onCreated?: () => void;
  children: ReactNode;
}) {
  const client = useQueryClient();
  const create = useMutation({
    mutationFn: (payload: Record<string, unknown>) => api(path, { method: "POST", body: JSON.stringify(payload) }),
    onSuccess: async () => {
      await client.invalidateQueries({ queryKey: [invalidate] });
      onCreated?.();
      onClose();
    },
  });
  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    create.mutate(toPayload(new FormData(event.currentTarget)));
  };
  return (
    <Drawer open onClose={onClose} title={title}>
      <form onSubmit={submit} className="space-y-5">
        {children}
        {create.isError && (
          <p role="alert" className="rounded-lg bg-danger-50 px-3 py-2 text-sm text-danger-700">
            {create.error.message}
          </p>
        )}
        <div className="flex gap-2">
          <Button type="submit" variant="accent" loading={create.isPending}>
            {submitLabel}
          </Button>
          <Button type="button" variant="ghost" onClick={onClose}>
            Cancel
          </Button>
        </div>
      </form>
    </Drawer>
  );
}

const text = (form: FormData, key: string) => String(form.get(key) ?? "").trim();
const optional = (form: FormData, key: string) => text(form, key) || null;
const number = (form: FormData, key: string) => Number(text(form, key));
/** Percent as typed (99.9) to the ratio the API expects, without floating-point noise. */
const ratio = (form: FormData, key: string) => Number((number(form, key) / 100).toFixed(6));

type FormProps = { onClose: () => void; onCreated?: () => void };

export function SloForm({ onClose, onCreated, agent }: FormProps & { agent?: string }) {
  return (
    <CreateDrawer
      title="New objective"
      path="/slos"
      invalidate="slo-status"
      submitLabel="Create objective"
      onClose={onClose}
      onCreated={onCreated}
      toPayload={(form) => ({
        name: text(form, "name"),
        agent_name: optional(form, "agent"),
        objective: ratio(form, "objective"),
        window_days: number(form, "window"),
        latency_target_ms: optional(form, "latency") === null ? null : number(form, "latency"),
      })}
    >
      <Field label="Name">
        <input
          name="name"
          required
          maxLength={255}
          className="field"
          placeholder="Support agent success"
          defaultValue={agent && `${agent} success`}
        />
      </Field>
      <Field label="Agent" hint="Leave empty to cover every agent.">
        <input name="agent" className="field" defaultValue={agent} />
      </Field>
      <div className="grid gap-5 sm:grid-cols-2">
        <Field label="Target success rate (%)">
          <input name="objective" type="number" required min={0.1} max={100} step="any" defaultValue={99} className="field" />
        </Field>
        <Field label="Period (days)">
          <input name="window" type="number" required min={1} max={90} defaultValue={7} className="field" />
        </Field>
      </div>
      <Field label="Maximum P95 latency (ms)" hint="Optional.">
        <input name="latency" type="number" min={1} step="any" className="field" />
      </Field>
    </CreateDrawer>
  );
}

export function BudgetForm({ onClose }: { onClose: () => void }) {
  return (
    <CreateDrawer
      title="New budget"
      path="/budgets"
      invalidate="budget-status"
      submitLabel="Create budget"
      onClose={onClose}
      toPayload={(form) => ({
        name: text(form, "name"),
        agent_name: optional(form, "agent"),
        period: text(form, "period"),
        limit_usd: number(form, "limit"),
        alert_threshold: ratio(form, "alert"),
        hard_stop: form.get("hard_stop") === "on",
      })}
    >
      <Field label="Name">
        <input name="name" required maxLength={255} className="field" placeholder="Monthly model spend" />
      </Field>
      <Field label="Agent" hint="Leave empty to cover every agent.">
        <input name="agent" className="field" />
      </Field>
      <div className="grid gap-5 sm:grid-cols-3">
        <Field label="Limit (USD)">
          <input name="limit" type="number" required min={0.01} step="any" className="field" />
        </Field>
        <Field label="Period">
          <select name="period" defaultValue="monthly" className="field">
            <option value="daily">Daily</option>
            <option value="weekly">Weekly</option>
            <option value="monthly">Monthly</option>
          </select>
        </Field>
        <Field label="Alert at (%)">
          <input name="alert" type="number" required min={0} max={100} defaultValue={80} className="field" />
        </Field>
      </div>
      <label className="flex items-start gap-2.5 text-sm text-ink-700">
        <input name="hard_stop" type="checkbox" className="mt-0.5 h-4 w-4 accent-accent-600" />
        Block routing when the limit is reached
      </label>
    </CreateDrawer>
  );
}

type Named = { id: string; name: string };

export function ExperimentForm({ onClose, onCreated, agent, currentModel }: FormProps & { agent?: string; currentModel?: string }) {
  const { data: models = [] } = useQuery<Named[]>({ queryKey: ["models"], queryFn: () => apiList("/models") });
  const { data: datasets, isSuccess } = useQuery<Named[]>({
    queryKey: ["datasets"],
    queryFn: () => apiList("/evaluations/datasets"),
  });
  const [picked, setPicked] = useState<string | null>(null);
  const baseline = picked ?? models.find((model) => model.name === currentModel)?.id ?? "";
  const options = (items: Named[]) =>
    items.map((item) => (
      <option key={item.id} value={item.id}>
        {item.name}
      </option>
    ));
  return (
    <CreateDrawer
      title="New experiment"
      path="/experiments"
      invalidate="experiments"
      submitLabel="Create draft"
      onClose={onClose}
      onCreated={onCreated}
      toPayload={(form) => ({
        name: text(form, "name"),
        baseline_model_id: text(form, "baseline"),
        candidate_model_id: text(form, "candidate"),
        dataset_id: text(form, "dataset"),
        evaluator: text(form, "evaluator"),
        mode: text(form, "mode"),
        traffic_percent: number(form, "traffic"),
        min_improvement: ratio(form, "improvement"),
        max_regression: ratio(form, "regression"),
      })}
    >
      <Field label="Name">
        <input name="name" required maxLength={255} className="field" defaultValue={agent && `Another model for ${agent}`} />
      </Field>
      <div className="grid gap-5 sm:grid-cols-2">
        <Field label="Current model">
          <select name="baseline" required className="field" value={baseline} onChange={(event) => setPicked(event.target.value)}>
            <option value="">Choose a model</option>
            {options(models)}
          </select>
        </Field>
        <Field label="Candidate model">
          <select name="candidate" required defaultValue="" className="field">
            <option value="">Choose a model</option>
            {options(models.filter((model) => model.id !== baseline))}
          </select>
        </Field>
        <Field label="Dataset" hint={isSuccess && datasets.length === 0 ? "Create a dataset through the API first." : undefined}>
          <select name="dataset" required defaultValue="" className="field">
            <option value="">Choose a dataset</option>
            {options(datasets ?? [])}
          </select>
        </Field>
        <Field label="Evaluator">
          <select name="evaluator" defaultValue="contains" className="field">
            {["contains", "exact_match", "numeric", "token_f1", "groundedness", "retrieval", "safety", "judge"].map((name) => (
              <option key={name}>{name}</option>
            ))}
          </select>
        </Field>
        <Field label="Mode" hint="Shadow never affects users.">
          <select name="mode" defaultValue="canary" className="field">
            <option value="canary">Canary</option>
            <option value="shadow">Shadow</option>
          </select>
        </Field>
        <Field label="Traffic to the candidate (%)">
          <input name="traffic" type="number" required min={0} max={100} defaultValue={10} className="field" />
        </Field>
        <Field label="Required improvement (points)">
          <input name="improvement" type="number" required min={0} max={100} step="any" defaultValue={0} className="field" />
        </Field>
        <Field label="Accepted regression (points)" hint="A larger drop rolls the experiment back.">
          <input name="regression" type="number" required min={0} max={100} step="any" defaultValue={0} className="field" />
        </Field>
      </div>
    </CreateDrawer>
  );
}
