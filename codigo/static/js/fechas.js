/* Campos de fecha en formato día/mes/año (dd/mm/aaaa) en todo el sistema.
   El texto se escribe con máscara; el botón abre el calendario del navegador sin depender de su idioma. */
(function () {
  function aIso(texto) {
    const m = /^(\d{2})\/(\d{2})\/(\d{4})$/.exec(texto || "");
    return m ? m[3] + "-" + m[2] + "-" + m[1] : "";
  }
  function desdeIso(iso) {
    const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(iso || "");
    return m ? m[3] + "/" + m[2] + "/" + m[1] : "";
  }
  function enmascarar(texto) {
    const d = texto.replace(/\D/g, "").slice(0, 8);
    if (d.length > 4) { return d.slice(0, 2) + "/" + d.slice(2, 4) + "/" + d.slice(4); }
    if (d.length > 2) { return d.slice(0, 2) + "/" + d.slice(2); }
    return d;
  }
  window.domaFecha = { aIso: aIso, desdeIso: desdeIso };

  document.querySelectorAll("[data-fecha]").forEach(function (campo) {
    const envoltura = campo.closest(".campo__envoltura");
    const calendario = envoltura.querySelector("[data-calendario]");
    const boton = envoltura.querySelector("[data-abrir-calendario]");
    campo.addEventListener("input", function (evento) {
      if (evento.inputType && evento.inputType.indexOf("delete") === 0) { return; }
      const nuevo = enmascarar(campo.value);
      if (nuevo !== campo.value) { campo.value = nuevo; }
    });
    boton.addEventListener("click", function () {
      calendario.value = aIso(campo.value);
      if (typeof calendario.showPicker === "function") {
        try { calendario.showPicker(); return; } catch (e) { /* sigue con el enfoque */ }
      }
      calendario.focus();
      calendario.click();
    });
    calendario.addEventListener("change", function () {
      campo.value = desdeIso(calendario.value);
      campo.dispatchEvent(new Event("input", { bubbles: true }));
      campo.focus();
    });
  });
})();
