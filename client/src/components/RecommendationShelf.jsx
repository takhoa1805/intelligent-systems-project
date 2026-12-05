import { Sparkles } from 'lucide-react';
import ProductCard from './ProductCard';
import useApi from '../hooks/useApi';
import { api } from '../api';
import { recommendationsFor } from '../prototype/data';

const LIMIT = 4;

export default function RecommendationShelf({ products, onAdd, context, kind = 'complementary', modelVersion, searchQuery = '', offline = true }) {
  const similar = kind === 'similar';
  const anchor = context?.[0];
  // Live mode: the trained model behind GET /api/recommendations. Preview mode: curated examples.
  const strategy = similar ? 'similar' : 'hybrid';
  const live = useApi(() => api.recommendations(anchor?.id, LIMIT, strategy), `${anchor?.id || 0}:${strategy}`, !offline);

  let items;
  let pill;
  let note;
  if (offline) {
    const anchors = context || products.filter((p) => p.category_slug === 'phones').slice(0, 1);
    items = recommendationsFor(anchors.length ? anchors : products.slice(0, 1), products)[kind];
    pill = `${modelVersion || 'hybrid-v0.2'} · preview`;
    note = 'Illustrative suggestions for this prototype.';
  } else {
    if (live.error || !live.data) return null;
    items = live.data.items;
    const placeholder = live.data.model === 'hybrid-placeholder-v0';
    pill = live.data.model;
    note = placeholder ? 'No trained model is active; showing the placeholder ranking.'
      : anchor ? 'Ranked by the active recommendation model.' : 'The most purchased products in the training period.';
  }
  if (!items.length) return null;

  const heading = !offline && !anchor ? 'Popular right now' : similar ? 'Similar products' : 'Frequently bought together';
  const intro = anchor ? `${similar ? 'Alternatives to' : 'Complete your'} ${anchor.name}${similar ? ', with related features and uses.' : ' setup.'}` : 'A few useful additions to complete your setup.';
  return <section className={`section recommendations ${similar ? 'similar-recommendations' : ''}`}>
    <div className="section-heading"><div><span className="kicker"><Sparkles size={15} /> {similar ? 'FIND YOUR FIT' : !offline && !anchor ? 'TRENDING' : 'BETTER TOGETHER'}</span><h2>{heading}</h2></div><div className="model-pill"><span /> {pill}</div></div>
    <p className="section-note">{intro} {note}</p>
    <div className="product-grid compact">{items.map((p) => <ProductCard key={p.id} product={p} onAdd={onAdd} searchQuery={searchQuery} />)}</div>
  </section>;
}
