import { Plus, Sparkles } from 'lucide-react';
import ProductVisual from './ProductVisual';
import useApi from '../hooks/useApi';
import { api } from '../api';
import { recommendationsFor } from '../prototype/data';

export default function CartRecommendations({ cart, products, addToCart, anchorProductId, offline = true }) {
  // The most recently added product is the context; fall back to the last cart line.
  const anchorId = anchorProductId && cart.some((item) => item.id === anchorProductId) ? anchorProductId : cart.at(-1)?.id;
  const live = useApi(() => api.recommendations(anchorId, 8, 'hybrid'), String(anchorId || 0), !offline && !!anchorId);
  if (!cart.length) return null;

  let recommendations;
  let caption;
  if (offline) {
    const { complementary, similar } = recommendationsFor(cart, products);
    recommendations = (complementary.length ? complementary : similar).slice(0, 2);
    caption = 'Illustrative suggestions';
  } else {
    const inCart = new Set(cart.map((item) => item.id));
    recommendations = (live.data?.items || []).filter((item) => !inCart.has(item.id)).slice(0, 2);
    caption = live.data?.model || '';
  }
  if (!recommendations.length) return null;
  return <section className="cart-recommendations"><div className="cart-rec-heading"><span><Sparkles size={14} /> COMPLETE YOUR BASKET</span><small>{caption}</small></div><div className="cart-rec-list">{recommendations.map((product) => <article key={product.id}><ProductVisual product={product} /><div><strong>{product.name}</strong><small>{product.reason}</small><small>${Number(product.price).toFixed(0)}</small></div><button type="button" aria-label={`Add ${product.name}`} onClick={() => addToCart(product, 'cart_recommendation')}><Plus size={16} /></button></article>)}</div></section>;
}
