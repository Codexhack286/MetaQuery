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
      navElement.classList.toggle("open");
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
