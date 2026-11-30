const form = document.getElementById("inquiry-form");
const statusEl = document.getElementById("form-status");
const totalEl = document.getElementById("order-total");
const rows = [...form.querySelectorAll(".order-row")];

const money = (n) => "₹" + n.toLocaleString("en-IN", { maximumFractionDigits: 2 });
const qtyOf = (row) => Math.max(0, parseFloat(row.querySelector("input").value) || 0);

function recalc() {
  let total = 0;
  rows.forEach((row) => {
    const sub = qtyOf(row) * parseFloat(row.dataset.price);
    row.querySelector(".o-sub").textContent = money(sub);
    row.classList.toggle("active", sub > 0);
    total += sub;
  });
  totalEl.textContent = money(total);
}

rows.forEach((row) => {
  const input = row.querySelector("input");
  input.addEventListener("input", recalc);
  row.querySelectorAll("button[data-d]").forEach((b) =>
    b.addEventListener("click", () => {
      const next = Math.min(100, Math.max(0, qtyOf(row) + 0.5 * Number(b.dataset.d)));
      input.value = next;
      recalc();
    })
  );
});

form.addEventListener("submit", async (e) => {
  e.preventDefault();
  const btn = form.querySelector("button[type=submit]");
  const fd = new FormData(form);
  const payload = {
    name: fd.get("name"),
    phone: fd.get("phone"),
    email: fd.get("email"),
    message: fd.get("message"),
    items: rows
      .filter((r) => qtyOf(r) > 0)
      .map((r) => ({ product_id: Number(r.dataset.id), quantity: qtyOf(r) })),
  };
  statusEl.className = "";
  statusEl.textContent = "Sending…";
  btn.disabled = true;
  try {
    const res = await fetch("/api/inquiries", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    const body = await res.json();
    if (res.ok) {
      statusEl.className = "ok";
      statusEl.textContent = body.message + (body.total ? ` Estimated total: ${money(body.total)}.` : "");
      form.reset();
      recalc();
    } else {
      const detail = Array.isArray(body.detail)
        ? body.detail.map((d) => {
            const f = d.loc[d.loc.length - 1];
            const msg = d.msg.replace("Value error, ", "");
            return typeof f === "string" && f !== "body" ? `${f}: ${msg}` : msg;
          }).join(" · ")
        : body.detail;
      statusEl.className = "err";
      statusEl.textContent = detail || "Something went wrong.";
    }
  } catch {
    statusEl.className = "err";
    statusEl.textContent = "Network error — please try again.";
  } finally {
    btn.disabled = false;
  }
});
recalc();