// Podgląd PDF w <dialog>: strony rysowane na <canvas>, gdy zbliżają się do
// widoku (dokumenty po kilkaset stron). pdf.js z Turbo (pobierz.py), nie z CDN.
let pdfjsLib;

export async function pokaz(okno, adres, nazwa, { pdfjs, teksty }) {
  const strony = okno.querySelector(".podglad-pdf-strony");
  const stan = okno.querySelector(".podglad-pdf-stan");
  okno.querySelector(".podglad-pdf-tytul").textContent = nazwa;
  okno.querySelector(".podglad-pdf-pobierz").href = adres;
  okno.querySelector(".podglad-pdf-zamknij").onclick = () => okno.close();
  strony.replaceChildren();
  stan.textContent = teksty.laduje;
  okno.showModal();

  pdfjsLib ??= await import(pdfjs + "pdf.min.mjs");
  pdfjsLib.GlobalWorkerOptions.workerSrc = pdfjs + "pdf.worker.min.mjs";
  let dokument;
  try {
    dokument = await pdfjsLib.getDocument({
      url: adres,
      cMapUrl: pdfjs + "cmaps/",
      standardFontDataUrl: pdfjs + "standard_fonts/",
      wasmUrl: pdfjs + "wasm/",
      iccUrl: pdfjs + "iccs/",
      isEvalSupported: false,
    }).promise;
  } catch (e) {
    console.error(e);
    stan.textContent = teksty.blad;
    return;
  }
  stan.textContent = `${dokument.numPages} ${teksty.strony}`;
  okno.addEventListener("close", () => dokument.destroy(), { once: true });

  const szerokosc = strony.clientWidth - 32;
  const obserwator = new IntersectionObserver(
    (wpisy) => {
      for (const w of wpisy) {
        if (!w.isIntersecting) continue;
        obserwator.unobserve(w.target);
        rysuj(dokument, Number(w.target.dataset.strona), w.target, szerokosc);
      }
    },
    { root: okno, rootMargin: "800px 0px" },
  );
  const pierwsza = await dokument.getPage(1);
  const v = pierwsza.getViewport({ scale: 1 });
  for (let i = 1; i <= dokument.numPages; i++) {
    const c = document.createElement("canvas");
    c.dataset.strona = i;
    c.width = szerokosc;
    c.height = Math.round((szerokosc * v.height) / v.width);
    c.setAttribute("aria-label", `${i} / ${dokument.numPages}`);
    strony.append(c);
    obserwator.observe(c);
  }
}

async function rysuj(dokument, numer, canvas, szerokosc) {
  const strona = await dokument.getPage(numer);
  const skala = (szerokosc / strona.getViewport({ scale: 1 }).width) * (window.devicePixelRatio || 1);
  const widok = strona.getViewport({ scale: skala });
  canvas.width = widok.width;
  canvas.height = widok.height;
  await strona.render({ canvas, viewport: widok }).promise;
}
