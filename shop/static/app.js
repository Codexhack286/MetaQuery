/**
 * AdaptiveShop — Client-side interaction & UI enhancements
 */

// Keep existing addToCart function intact with enhanced feedback
async function addToCart(productId, qty = 1) {
  try {
    const body = new URLSearchParams({ product_id: String(productId), qty: String(qty) });
    const res = await fetch("/cart/add", { method: "POST", body });
    if (res.redirected) {
      window.location.href = res.url;
    } else if (res.ok) {
      window.location.href = "/cart";
    } else {
      const text = await res.text();
      alert("Failed to add to cart: " + (text || res.statusText));
    }
  } catch (err) {
    console.error("Cart error:", err);
    window.location.href = "/cart";
  }
}

document.addEventListener("DOMContentLoaded", () => {
  // Mobile Nav Toggle
  const toggleBtn = document.querySelector(".menu-toggle");
  const navElement = document.querySelector("header nav");
  if (toggleBtn && navElement) {
    toggleBtn.addEventListener("click", () => {
      const open = navElement.classList.toggle("open");
      toggleBtn.setAttribute("aria-expanded", String(open));
    });
  }

  // Active Link Highlighting
  const currentPath = window.location.pathname;
  const navLinks = document.querySelectorAll("header nav a");
  navLinks.forEach((link) => {
    const href = link.getAttribute("href");
    if (!href) return;
    if (href === "/" && currentPath === "/") {
      link.classList.add("active");
    } else if (href !== "/" && currentPath.startsWith(href)) {
      link.classList.add("active");
    }
  });

  // Live catalog search (progressive enhancement over the plain form submit)
  const searchInput = document.getElementById("live-search");
  if (searchInput && document.querySelector(".product-grid")) {
    let timer = null;
    let seq = 0;
    searchInput.addEventListener("input", () => {
      clearTimeout(timer);
      timer = setTimeout(async () => {
        const mySeq = ++seq;
        const params = new URLSearchParams(window.location.search);
        params.set("q", searchInput.value);
        if (!searchInput.value) params.delete("q");
        try {
          const res = await fetch("/products?" + params.toString());
          if (!res.ok) return;
          const html = await res.text();
          if (mySeq !== seq) return;
          const doc = new DOMParser().parseFromString(html, "text/html");
          const fresh = doc.querySelector(".product-grid");
          const current = document.querySelector(".product-grid");
          if (fresh && current) current.replaceWith(fresh);
          window.history.replaceState(null, "", "/products?" + params.toString());
        } catch (err) {
          console.error("Live search error:", err);
        }
      }, 300);
    });
  }

  // Optimize run progress (multi-second shadow validation)
  const optimizeForm = document.querySelector('form[action="/optimize/run"]');
  if (optimizeForm) {
    optimizeForm.addEventListener("submit", () => {
      const btn = document.getElementById("optimize-run-btn");
      const status = document.getElementById("optimize-status");
      if (btn) {
        btn.disabled = true;
        btn.textContent = "Validating…";
      }
      if (status) {
        const started = Date.now();
        status.textContent = "Running candidates on shadow DB…";
        const tick = setInterval(() => {
          if (!document.body.contains(status)) {
            clearInterval(tick);
            return;
          }
          status.textContent =
            "Running candidates on shadow DB… " + Math.round((Date.now() - started) / 1000) + "s";
        }, 1000);
      }
    });
  }

  // Quantity Stepper support
  document.querySelectorAll(".qty-stepper").forEach((stepper) => {
    const input = stepper.querySelector("input[name='qty']");
    const decBtn = stepper.querySelector(".btn-dec");
    const incBtn = stepper.querySelector(".btn-inc");

    if (input && decBtn && incBtn) {
      decBtn.addEventListener("click", () => {
        const val = parseInt(input.value, 10) || 1;
        if (val > 1) input.value = val - 1;
      });
      incBtn.addEventListener("click", () => {
        const val = parseInt(input.value, 10) || 1;
        input.value = val + 1;
      });
    }
  });
});
