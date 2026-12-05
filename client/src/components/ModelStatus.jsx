import { BrainCircuit, CheckCircle2, CircleDashed } from 'lucide-react';
import useApi from '../hooks/useApi';
import { api } from '../api';

const percent = (value) => (typeof value === 'number' ? `${(value * 100).toFixed(1)}%` : '—');

export default function ModelStatus({ lab, offline = true }) {
  const live = useApi(() => api.recommendationModel(), 'model', !offline);
  if (offline) return <PreviewStatus lab={lab} />;

  const active = live.data?.active;
  if (!active) {
    return <section className="panel active-model-panel">
      <div className="panel-head"><div><span>RECOMMENDATION MODEL</span><h3>Active configuration</h3></div><span className="state-badge muted"><CircleDashed size={13} /> {live.loading ? 'Loading' : 'None active'}</span></div>
      <div className="active-model-body"><div className="model-icon"><BrainCircuit /></div><div><h2>hybrid-placeholder-v0</h2><p>{live.error ? 'Model status is unavailable.' : 'No trained version is active; the storefront uses the category placeholder.'}</p></div></div>
      <p className="quiet-note">Train, evaluate, publish and activate a version with the ML pipeline (npm run ml:*).</p>
    </section>;
  }
  const weights = active.hybrid?.weights || {};
  const basket = active.evaluation?.basket || {};
  return <section className="panel active-model-panel">
    <div className="panel-head"><div><span>RECOMMENDATION MODEL</span><h3>Active configuration</h3></div><span className="state-badge"><CheckCircle2 size={13} /> Active</span></div>
    <div className="active-model-body"><div className="model-icon"><BrainCircuit /></div><div><h2>{active.version}</h2><p>Association rules + word embeddings, weighted reciprocal-rank fusion</p></div></div>
    <dl className="model-details">
      <div><dt>Dataset</dt><dd>Warehouse batch {active.dw_batch_id ?? '—'} · trained before {active.dataset?.test_from ?? '—'}</dd></div>
      <div><dt>Fusion weights</dt><dd>Rules {weights.rule ?? '—'} · category {weights.category ?? '—'} · similar {weights.similar ?? '—'}</dd></div>
      <div><dt>Recall@{basket.k ?? 10}</dt><dd>{percent(basket.hybrid?.recall)} (popularity {percent(basket.popular?.recall)})</dd></div>
      <div><dt>Catalogue coverage</dt><dd>{percent(basket.hybrid?.coverage)}</dd></div>
    </dl>
    <p className="quiet-note">Activated {active.activated_at ? new Date(active.activated_at).toLocaleString() : '—'}. Experiment details are in MLflow (run {active.mlflow_run_id?.slice(0, 8) ?? '—'}).</p>
  </section>;
}

function PreviewStatus({ lab }) {
  const active = lab.models.find((model) => model.version === lab.active);
  return <section className="panel active-model-panel">
    <div className="panel-head"><div><span>RECOMMENDATION MODEL</span><h3>Active configuration</h3></div><span className="state-badge"><CheckCircle2 size={13} /> Active · preview</span></div>
    <div className="active-model-body"><div className="model-icon"><BrainCircuit /></div><div><h2>{active.version}</h2><p>Association rules + product embeddings</p></div></div>
    <dl className="model-details"><div><dt>Dataset version</dt><dd>{active.dataset}</dd></div><div><dt>Ranking strategy</dt><dd>Rules 60% · similarity 40%</dd></div><div><dt>Fallback</dt><dd>Popular available products</dd></div><div><dt>Serving mode</dt><dd>Hardcoded recommendation examples</dd></div></dl>
    <p className="quiet-note">Illustrative model metadata. Selection and activation are managed in the Data Science workspace.</p>
  </section>;
}
