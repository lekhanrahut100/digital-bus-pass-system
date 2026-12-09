/* Digital Bus Pass System — shared UI behaviour */
(function () {
  "use strict";
  const $ = (s, r = document) => r.querySelector(s);
  const $$ = (s, r = document) => Array.from(r.querySelectorAll(s));

  /* ---------------- toasts ---------------- */
  const ICONS = { success: "bi-check-circle-fill", danger: "bi-x-octagon-fill",
                  warning: "bi-exclamation-triangle-fill", info: "bi-info-circle-fill" };
  function dismiss(t) { t.classList.add("hide"); setTimeout(() => t.remove(), 300); }
  window.showToast = function (msg, kind = "info") {
    let stack = $(".toast-stack");
    if (!stack) { stack = document.createElement("div"); stack.className = "toast-stack"; document.body.appendChild(stack); }
    const t = document.createElement("div");
    t.className = `toast-x ${kind}`;
    t.setAttribute("role", "status");
    t.innerHTML = `<div class="t-ic"><i class="bi ${ICONS[kind] || ICONS.info}"></i></div><div></div>
                   <button type="button" class="btn-close" aria-label="Close"></button>`;
    t.children[1].textContent = msg;
    t.querySelector(".btn-close").onclick = () => dismiss(t);
    stack.appendChild(t);
    setTimeout(() => dismiss(t), 6000);
  };
  $$(".toast-x").forEach((t, i) => {
    t.querySelector(".btn-close")?.addEventListener("click", () => dismiss(t));
    setTimeout(() => dismiss(t), 6000 + i * 600);
  });

  /* ---------------- loader ---------------- */
  const loader = $(".page-loader");
  function showLoader(text) {
    if (!loader) return;
    if (text) loader.querySelector("p").textContent = text;
    loader.classList.add("show");
  }
  window.addEventListener("pageshow", () => loader && loader.classList.remove("show"));

  function setBusy(form) {
    const btn = form.querySelector("[type=submit]");
    if (btn && !btn.dataset.busy) {
      btn.dataset.busy = "1";
      btn.dataset.label = btn.innerHTML;
      btn.disabled = true;
      btn.innerHTML = `<span class="spinner-border me-2" role="status"></span>${btn.dataset.loadingText || "Please wait…"}`;
    }
    if (form.dataset.loader) showLoader(form.dataset.loader);
  }

  /* ---------------- confirm modal ---------------- */
  const modalEl = $("#confirmModal");
  let pendingForm = null;
  if (modalEl && window.bootstrap) {
    const modal = new bootstrap.Modal(modalEl);
    $("#confirmOk").addEventListener("click", () => {
      modal.hide();
      if (pendingForm) { const f = pendingForm; pendingForm = null; f.dataset.confirmed = "1"; f.requestSubmit ? f.requestSubmit() : f.submit(); }
    });
    window.askConfirm = function (form) {
      $("#confirmTitle").textContent = form.dataset.confirmTitle || "Are you sure?";
      $("#confirmText").textContent = form.dataset.confirm;
      const ok = $("#confirmOk");
      ok.textContent = form.dataset.confirmBtn || "Yes, continue";
      ok.className = "btn " + (form.dataset.confirmKind === "primary" ? "btn-grad" : "btn-danger");
      const ic = $(".confirm-ic", modalEl);
      ic.style.background = form.dataset.confirmKind === "primary" ? "#eef2ff" : "";
      ic.style.color = form.dataset.confirmKind === "primary" ? "var(--primary)" : "";
      pendingForm = form;
      modal.show();
    };
  }

  /* ---------------- forms: validation + confirm + loading ---------------- */
  document.addEventListener("submit", (e) => {
    const form = e.target;
    if (form.classList.contains("needs-validation") && !form.checkValidity()) {
      e.preventDefault();
      form.classList.add("was-validated");
      const first = form.querySelector(":invalid");
      if (first) { first.focus({ preventScroll: true }); first.scrollIntoView({ behavior: "smooth", block: "center" }); }
      showToast("Please fill in the highlighted fields.", "danger");
      return;
    }
    if (form.dataset.confirm && !form.dataset.confirmed && window.askConfirm) {
      e.preventDefault();
      askConfirm(form);
      return;
    }
    delete form.dataset.confirmed;
    if (form.method.toLowerCase() === "post" || form.dataset.loading !== undefined) setBusy(form);
  }, true);

  // Matching-password check
  $$("[data-match]").forEach((el) => {
    const other = $(el.dataset.match);
    const check = () => el.setCustomValidity(el.value && el.value !== other.value ? "Passwords do not match." : "");
    el.addEventListener("input", check); other.addEventListener("input", check);
  });

  // Password visibility toggle
  $$(".toggle-pw").forEach((b) => b.addEventListener("click", () => {
    const input = b.parentElement.querySelector("input");
    const show = input.type === "password";
    input.type = show ? "text" : "password";
    b.innerHTML = `<i class="bi bi-eye${show ? "-slash" : ""}"></i>`;
    b.setAttribute("aria-label", show ? "Hide password" : "Show password");
  }));

  // Password strength meter
  $$("[data-strength]").forEach((input) => {
    const bar = $(input.dataset.strength);
    const label = $(input.dataset.strength + "-label");
    input.addEventListener("input", () => {
      const v = input.value; let s = 0;
      if (v.length >= 8) s++; if (/[A-Z]/.test(v) && /[a-z]/.test(v)) s++; if (/\d/.test(v)) s++; if (/[^A-Za-z0-9]/.test(v)) s++;
      const map = [["0%", "#e2e8f0", ""], ["25%", "#ef4444", "Weak"], ["50%", "#f59e0b", "Fair"], ["75%", "#3b82f6", "Good"], ["100%", "#10b981", "Strong"]];
      const [w, c, t] = map[v ? Math.max(s, 1) : 0];
      bar.style.width = w; bar.style.background = c;
      if (label) label.textContent = t ? `Strength: ${t}` : "";
    });
  });

  /* ---------------- file upload tiles ---------------- */
  $$(".upload-tile").forEach((tile) => {
    const input = tile.querySelector("input[type=file]");
    const nameEl = tile.querySelector(".ut-name");
    const preview = tile.querySelector(".ut-preview");
    const icon = tile.querySelector(".ut-icon");
    const defaultName = nameEl.textContent;
    const max = 5 * 1024 * 1024;
    ["dragenter", "dragover"].forEach((ev) => tile.addEventListener(ev, () => tile.classList.add("dragover")));
    ["dragleave", "drop"].forEach((ev) => tile.addEventListener(ev, () => tile.classList.remove("dragover")));
    input.addEventListener("change", () => {
      const f = input.files[0];
      tile.classList.remove("has-file", "is-invalid");
      input.setCustomValidity("");
      preview.style.display = "none"; icon.style.display = "";
      if (!f) { nameEl.textContent = defaultName; return; }
      const ext = f.name.split(".").pop().toLowerCase();
      const allowed = (input.accept || "").replace(/\./g, "").split(",").map((x) => x.trim());
      let err = "";
      if (allowed.length && allowed[0] && !allowed.includes(ext)) err = `Only ${allowed.join(", ").toUpperCase()} files allowed`;
      else if (f.size > max) err = "File is larger than 5 MB";
      if (err) {
        tile.classList.add("is-invalid"); input.setCustomValidity(err);
        nameEl.innerHTML = `<span class="text-danger fw-semibold"><i class="bi bi-exclamation-circle"></i> ${err}</span>`;
        return;
      }
      tile.classList.add("has-file");
      const kb = f.size < 1048576 ? `${Math.round(f.size / 1024)} KB` : `${(f.size / 1048576).toFixed(1)} MB`;
      nameEl.innerHTML = `<span class="text-success fw-semibold"><i class="bi bi-check-circle-fill"></i> Ready</span> · `;
      nameEl.append(document.createTextNode(`${f.name} (${kb})`));
      if (f.type.startsWith("image/")) {
        preview.src = URL.createObjectURL(f); preview.style.display = "block"; icon.style.display = "none";
      } else { icon.innerHTML = '<i class="bi bi-file-earmark-pdf-fill"></i>'; }
    });
  });

  /* ---------------- sidebar (mobile) ---------------- */
  const sidebar = $(".sidebar"), backdrop = $(".sidebar-backdrop");
  $$("[data-toggle-sidebar]").forEach((b) => b.addEventListener("click", () => {
    sidebar.classList.toggle("open"); backdrop.classList.toggle("show");
  }));
  backdrop?.addEventListener("click", () => { sidebar.classList.remove("open"); backdrop.classList.remove("show"); });

  /* ---------------- public nav ---------------- */
  const nav = $(".nav-public");
  if (nav) {
    const onScroll = () => nav.classList.toggle("scrolled", window.scrollY > 30);
    onScroll(); window.addEventListener("scroll", onScroll, { passive: true });
    const links = $$(".nav-public .nav-link[href^='#'], .nav-public .nav-link[href*='/#']");
    const sections = links.map((l) => $(l.hash)).filter(Boolean);
    if (sections.length && "IntersectionObserver" in window) {
      const io = new IntersectionObserver((entries) => entries.forEach((en) => {
        if (en.isIntersecting) links.forEach((l) => l.classList.toggle("active", l.hash === "#" + en.target.id));
      }), { rootMargin: "-45% 0px -50% 0px" });
      sections.forEach((s) => io.observe(s));
    }
    links.forEach((l) => l.addEventListener("click", () => {
      const c = $(".navbar-collapse.show"); if (c && window.bootstrap) bootstrap.Collapse.getOrCreateInstance(c).hide();
    }));
  }

  /* ---------------- reveal on scroll ---------------- */
  if ("IntersectionObserver" in window) {
    const io = new IntersectionObserver((entries) => entries.forEach((en) => {
      if (en.isIntersecting) { en.target.classList.add("in"); io.unobserve(en.target); }
    }), { threshold: .12 });
    $$(".reveal").forEach((el) => io.observe(el));
  } else { $$(".reveal").forEach((el) => el.classList.add("in")); }

  /* ---------------- animated counters ---------------- */
  const countIO = "IntersectionObserver" in window ? new IntersectionObserver((entries) => entries.forEach((en) => {
    if (!en.isIntersecting) return;
    const el = en.target, end = parseFloat(el.dataset.count) || 0, suffix = el.dataset.suffix || "";
    const t0 = performance.now(), dur = 1200;
    const step = (t) => {
      const p = Math.min((t - t0) / dur, 1), e = 1 - Math.pow(1 - p, 3);
      el.textContent = Math.round(end * e).toLocaleString("en-IN") + suffix;
      if (p < 1) requestAnimationFrame(step);
    };
    requestAnimationFrame(step); countIO.unobserve(el);
  })) : null;
  $$("[data-count]").forEach((el) => countIO ? countIO.observe(el) : (el.textContent = el.dataset.count));

  /* ---------------- 3D tilt ---------------- */
  const canHover = window.matchMedia("(hover: hover)").matches && !window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  if (canHover) {
    $$("[data-tilt]").forEach((el) => {
      const max = parseFloat(el.dataset.tilt) || 8;
      el.addEventListener("mousemove", (e) => {
        const r = el.getBoundingClientRect();
        const x = (e.clientX - r.left) / r.width - .5, y = (e.clientY - r.top) / r.height - .5;
        el.style.transform = `perspective(1000px) rotateY(${x * max}deg) rotateX(${-y * max}deg)`;
      });
      el.addEventListener("mouseleave", () => (el.style.transform = ""));
    });
    const stage = $(".stage");
    if (stage) {
      const inner = $(".stage-inner", stage);
      window.addEventListener("mousemove", (e) => {
        const x = e.clientX / innerWidth - .5, y = e.clientY / innerHeight - .5;
        inner.style.transform = `rotateY(${x * 10}deg) rotateX(${-y * 8}deg)`;
      }, { passive: true });
    }
  }

  /* ---------------- clickable rows + copy ---------------- */
  $$("tr[data-href]").forEach((tr) => {
    tr.style.cursor = "pointer";
    tr.addEventListener("click", (e) => { if (!e.target.closest("a,button,form,input,select")) location.href = tr.dataset.href; });
  });
  $$("[data-copy]").forEach((b) => b.addEventListener("click", async () => {
    try { await navigator.clipboard.writeText(b.dataset.copy); showToast("Link copied to clipboard.", "success"); }
    catch { showToast("Couldn't copy — please copy the link manually.", "warning"); }
  }));
  $$("[data-print]").forEach((b) => b.addEventListener("click", () => window.print()));

  // Auto-submit filter selects
  $$("[data-autosubmit]").forEach((el) => el.addEventListener("change", () => el.form.submit()));
})();
