async function addToCart(productId, qty = 1) {
  const body = new URLSearchParams({ product_id: String(productId), qty: String(qty) });
  const res = await fetch("/cart/add", { method: "POST", body });
  if (res.redirected) {
    window.location.href = res.url;
  } else if (res.ok) {
    window.location.href = "/cart";
  }
}
