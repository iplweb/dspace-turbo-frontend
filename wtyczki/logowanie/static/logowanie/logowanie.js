// Wtyczka logowanie: okienko „Zaloguj” w nagłówku Turbo (docs/plugins.md).
//
// Hasło idzie z przeglądarki prosto do REST DSpace'a (ta sama domena co
// Turbo), nigdy do Turbo. Przebieg:
//  1. GET  {rest}/api/security/csrf      → nagłówek DSPACE-XSRF-TOKEN
//  2. POST {rest}/api/authn/login         → 200 i token (JWT) w nagłówku
//                                           Authorization; 401: złe dane
//  3. GET  {rest}/api/authn/oidc z tym tokenem: DSpace widzi zalogowanego
//     użytkownika, odświeża token i oddaje go w tymczasowym ciasteczku
//     Authorization-cookie (HttpOnly, Secure, SameSite=None, ścieżka
//     /server/api/authn) — tak samo jak po powrocie z Shibboleth/ORCID/OIDC.
//  4. GET  {rest}/api/authn/status bez tokenu: sprawdza, że ciasteczko działa.
//  5. Przejście do tej samej strony w panelu. Angular przy starcie pyta
//     /authn/status (z ciasteczkiem), wymienia je na swój token
//     (POST /authn/login) i DSpace kasuje ciasteczko.
(function () {
  "use strict";
  var okno = document.getElementById("logowanie");
  if (!okno || !window.fetch || !window.URLSearchParams) return;
  var rest = okno.getAttribute("data-rest");
  var formularz = okno.querySelector("form");
  var blad = okno.querySelector(".logowanie-blad");
  var przycisk = formularz.querySelector("button[type=submit]");
  var napis = przycisk.textContent;

  // Bez JS działa zwykły link „Log in” (do logowania w panelu); z JS okienko.
  var link = document.querySelector(".narzedzia > a.zaloguj");
  if (link) link.hidden = true;
  okno.hidden = false;
  okno.addEventListener("toggle", function () {
    if (okno.open) formularz.elements.user.focus();
  });

  function Blad(rodzaj) {
    this.rodzaj = rodzaj;
  }

  function tokenCsrf() {
    return fetch(rest + "/api/security/csrf", {
      credentials: "same-origin",
      cache: "no-store",
    }).then(function (r) {
      var token = r.headers.get("DSPACE-XSRF-TOKEN");
      if (!token) throw new Blad("inny");
      return token;
    });
  }

  function zaloguj(email, haslo, ponowienie) {
    return tokenCsrf()
      .then(function (csrf) {
        return fetch(rest + "/api/authn/login", {
          method: "POST",
          credentials: "same-origin",
          headers: {
            "X-XSRF-TOKEN": csrf,
            "Content-Type": "application/x-www-form-urlencoded",
          },
          body: new URLSearchParams({ user: email, password: haslo }),
        });
      })
      .then(function (r) {
        // 403: nieaktualny token CSRF (np. zmieniony w innej karcie) — raz jeszcze.
        if (r.status === 403 && !ponowienie) return zaloguj(email, haslo, true);
        if (r.status === 401) throw new Blad("zle");
        var jwt = r.headers.get("Authorization");
        if (!r.ok || !jwt) throw new Blad("inny");
        return jwt;
      });
  }

  function ciasteczkoDlaPanelu(jwt) {
    var powrot = location.origin + rest + "/api/authn/status";
    return fetch(rest + "/api/authn/oidc?redirectUrl=" + encodeURIComponent(powrot), {
      credentials: "same-origin",
      cache: "no-store",
      redirect: "manual",
      headers: { Authorization: jwt },
    })
      .then(function (r) {
        // Sukces to przekierowanie (302), którego tu nie śledzimy.
        if (r.type !== "opaqueredirect") throw new Blad("inny");
        return fetch(rest + "/api/authn/status", {
          credentials: "same-origin",
          cache: "no-store",
          headers: { Accept: "application/json" },
        });
      })
      .then(function (r) {
        return r.ok ? r.json() : {};
      })
      .then(function (stan) {
        if (!stan.authenticated) throw new Blad("inny");
      });
  }

  function pokazBlad(rodzaj) {
    blad.textContent = blad.getAttribute(rodzaj === "zle" ? "data-zle" : "data-inny");
    if (rodzaj !== "zle" && link) {
      // Zapasowo: zwykłe logowanie w panelu (/login przekierowuje do panelu).
      var a = document.createElement("a");
      a.href = link.getAttribute("href");
      a.textContent = link.textContent + " →";
      blad.appendChild(document.createTextNode(" "));
      blad.appendChild(a);
    }
    blad.hidden = false;
  }

  formularz.addEventListener("submit", function (e) {
    e.preventDefault();
    var email = formularz.elements.user.value.trim();
    var haslo = formularz.elements.password.value;
    if (!email || !haslo) {
      (email ? formularz.elements.password : formularz.elements.user).focus();
      return;
    }
    blad.hidden = true;
    przycisk.disabled = true;
    przycisk.textContent = przycisk.getAttribute("data-czekaj");
    zaloguj(email, haslo)
      .then(ciasteczkoDlaPanelu)
      .then(function () {
        var tu = location.pathname + location.search;
        location.assign(okno.getAttribute("data-panel") + "?next=" + encodeURIComponent(tu));
      })
      .catch(function (err) {
        if (!(err instanceof Blad)) console.error(err);
        pokazBlad(err instanceof Blad ? err.rodzaj : "inny");
        formularz.elements.password.value = "";
        przycisk.disabled = false;
        przycisk.textContent = napis;
        (err && err.rodzaj === "zle" ? formularz.elements.password : przycisk).focus();
      });
  });
})();
