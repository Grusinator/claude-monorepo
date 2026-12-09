// P10 planning board: the kg N slider shows its value and recalculates when let go.
(function () {
  const form = document.getElementById("bord");
  if (!form) return;
  form.querySelectorAll("input[data-regn]").forEach((r) => {
    const out = r.parentElement.querySelector("output");
    r.addEventListener("input", () => { if (out) out.textContent = r.value; });
    r.addEventListener("change", () => {
      const go = document.createElement("input");
      go.type = "hidden"; go.name = "handling"; go.value = "regn";
      form.appendChild(go);
      form.submit();
    });
  });
  form.querySelectorAll("select[name^=kode_], input[name^=vandes_], input[name^=efter_]").forEach((el) => {
    el.addEventListener("change", () => form.querySelector("button[value=regn]").click());
  });
})();
