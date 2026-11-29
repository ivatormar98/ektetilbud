# Plan: Ektetilbud como proyecto personal

Objetivo: lanzarlo casi sin gastar y, si la gente lo usa, hacerlo crecer. Si no, te queda una herramienta útil para ti.

Estado a 28 de noviembre de 2026: la web está en producción en [ektetilbud.no](https://ektetilbud.no), con chollos publicados a mano. Todavía no hay catálogos de afiliado conectados, así que `precios.db` está vacía.

## 1. De dónde salen las ofertas

| Fuente | Qué da | Cómo conseguirla | Estado |
|---|---|---|---|
| **Chollos a mano** (`chollos.csv`, `nuevo_chollo.py`) | Ofertas verificadas con las reglas del motor, con fotos de prensa y nota de la redacción | Buscar, comprobar y guardar con `nuevo_chollo.py` | En marcha desde el 28-11-2026 |
| **Adtraction** | Catálogo diario por tienda: precio, foto, EAN y enlace que cobra comisión. Komplett está aquí | Alta como sitio y solicitar cada tienda | Solicitado; hay que volver a enviarlo **antes del 25-01-2027** con más tráfico y contenido |
| **Partner-ads, Awin, Tradedoubler, Addrevenue** | Lo mismo, con otras tiendas | Igual; en cada red, mira qué tiendas noruegas tiene | Pendiente |
| **Prisvakt** (`prisvakt.py`, desde el 29-11-2026) | Precio diario de ~160 productos leído de la ficha de 8 tiendas que lo permiten (Power, Zalando, XXL, Kjell, Jula, Intersport, Sport 1, Outnorth). Llena `precios.db`: chollos automáticos a los 14 días y descuentos falsos a los 30 | Ampliar `prisvakt.csv` con URLs (unos 25 por tienda) | En marcha; sin fotos de tienda |
| **Nuestro historial** (`pipeline.py` + `precios.db`; `precios_vistos.csv` para los chollos a mano) | Descuento real, descuentos falsos y el gráfico de precios de la ficha | Automático con los catálogos; a mano cada vez que revisas un precio | El registro manual empezó el 28-11-2026 |
| **API de socios de Prisjakt** (Partner Search API) | Cuánto está un producto por debajo de su tendencia de 90 días, con licencia, y enlaces que pagan por clic. **No** da la serie de precios completa | [Formulario de socio](https://prisjakt.lime-forms.com/forms/KyiGQjNsLZUWAxOWaHRS); pide número de organización | Bloqueado: no hay empresa todavía (ver punto 5) |
| **Usuarios** | Cupones, tiendas sin afiliación, ofertas en tienda física | Formulario «enviar oferta» y votos | Fase 3, solo si hay uso |
| **Boletines y páginas de campaña de las tiendas** | Ofertas de Black Week, rebajas de enero | Seleccionarlas a mano | Puntual |
| **Web de Prisjakt y Prisradar** | — | Solo para comprobar precios tú mismo | Nunca publicar sus datos, imágenes ni gráficas |

## 2. Lanzamiento

### Fase 0 · La base — hecha

- [x] Web en noruego (bokmål).
- [x] Nombre **Ektetilbud** y dominio `ektetilbud.no` (comprado en Norgesdomene), con HTTPS.
- [x] Alojamiento gratis en GitHub Pages. Un GitHub Action se ejecuta cada día y con cada push: descarga los catálogos, ejecuta `pipeline.py` y publica `salida/`.
- [x] Páginas «Om oss», «Personvern» (RGPD completo) y aviso de enlaces de afiliado («Reklamelenke»).
- [x] Analítica sin cookies con GoatCounter, sin banner de cookies.
- [x] Google Search Console verificado y sitemap enviado.
- [x] Correo kontakt@ektetilbud.no, reenviado con ImprovMX.
- [x] Guía «Black Friday og Cyber Monday: slik sjekker du om rabatten er ekte».

### Fase 1 · Hasta enero: contenido, tráfico y catálogos

- **Chollos a mano cada pocos días.** Los actuales caducan el 30-11-2026. Fotos solo de salas de prensa, catálogos de afiliado o propias, al menos 3 por chollo.
- **Registrar precios:** cada vez que revises un chollo, añade una línea en `precios_vistos.csv` para que el gráfico tenga línea. El historial no se puede recuperar hacia atrás (ver punto 4).
- **Redes de afiliados:**
  - Volver a solicitar Adtraction antes del 25-01-2027.
  - Darse de alta en Partner-ads y Awin. Amazon queda fuera: solo tiendas noruegas.
  - Pedir 5–10 tiendas. Además de electrónica, mete hogar, deporte y belleza, que pagan más comisión.
- **Empresa:** mira el punto 5 antes de cobrar nada o de solicitar lo que pida número de organización.

### Fase 2 · Meses 1–2: primeros usuarios

- **Alertas automáticas en Telegram:** hecho (`telegram.py`, 29-11-2026). Falta crear el canal y el bot y poner los secretos (ver README). Facebook, Reddit y Diskusjon se publican a mano: no tienen una API permitida para esto y sus normas castigan la autopromoción automática.
- **Boletín semanal «Ukens falske tilbud»** (MailerLite o Buttondown, gratis hasta unos 1 000 suscriptores). Es el gancho más compartible.
- **Dónde moverlo:**
  - Hilos de ofertas de Diskusjon.no y r/norge, respetando sus normas sobre autopromoción.
  - Grupos de Facebook de ahorro, amigos y compañeros.
  - Los textos ya están en `../seo/posts-cyber-monday.md`.
- **Calendario:** las rebajas de después de Navidad y enero (*mellomjulssalg*, *januarsalg*) son el primer gran momento realista.

### Fase 3 · Meses 3–6: comunidad (solo si hay uso)

- Formulario «enviar oferta», votos que suben o bajan la temperatura y comentarios.
- Necesita un pequeño backend con capa gratuita (Supabase o Cloudflare D1) y tiempo de moderación.

## 3. Cómo saber si funciona (revisión a los 90 días, hacia finales de febrero de 2027)

| Señal | Objetivo |
|---|---|
| Visitas (GoatCounter) | ≥ 1 000 por semana |
| Suscriptores (boletín + Telegram) | ≥ 300 |
| Clics hacia tiendas | ≥ 20 % de las visitas |
| Comisiones | Las primeras confirmadas, para calcular cuánto ganas por clic |

- **Si se cumple:** más tiendas, comunidad y plantearse dedicarle más horas.
- **Si no:** se queda como herramienta personal, que cuesta casi nada mantener.

## 4. Historial de precios: qué se puede y qué no

La ficha de cada chollo tiene un gráfico de hasta un año, pero solo con precios que podamos publicar legalmente. Investigado el 28-11-2026:

| Fuente | Resultado |
|---|---|
| Archive.org (Wayback) y Common Crawl | No sirven. Las copias de Elkjøp guardan su pantalla antibots y hay muy pocas copias |
| Leer el precio directamente en las tiendas | Elkjøp responde 429 y NetOnNet 403. No nos saltamos ese bloqueo |
| PriceRunner | No opera en Noruega |
| prisguiden.no | Ahora redirige a Klarna |
| Keepa | Tiene historial con licencia, pero solo de Amazon |
| Herramientas comerciales de seguimiento de precios | Solo registran desde el alta y cuestan cientos de euros al mes |
| Copiar a mano las gráficas de Prisjakt | Va contra sus condiciones y contra el derecho de bases de datos de la UE. Descartado |
| **API de socios de Prisjakt** | La única vía con licencia: cuánto está el precio por debajo de la tendencia de 90 días, más enlaces que pagan por clic. En la solicitud preguntamos si podemos guardar sus precios cada día para dibujar nuestra propia gráfica |

Conclusión: el historial completo se construye desde hoy con `precios_vistos.csv` (a mano), los catálogos de afiliado (cada día, en cuanto entren) y, si su contrato lo permite, la API de Prisjakt.

## 5. Empresa (enkeltpersonforetak)

- **Para qué hace falta:** las redes de afiliados y Prisjakt pagan a una empresa, y el formulario de socio de Prisjakt pide número de organización. **Todavía no está registrada.**
- **Coste (tarifa de 2026):** registrar una empresa individual solo en el Enhetsregisteret cuesta **2 181 kr** online (2 746 kr en papel), una sola vez y sin cuota anual. Se hace en Altinn con «Samordnet registermelding», con fødselsnummer o D-nummer y BankID o MinID. El Foretaksregisteret es voluntario y cuesta aparte (3 883 kr si te registras en los dos a la vez).
- **Después del alta:**
  - Presentar las cuentas es gratis, pero hay multa si no las presentas a tiempo.
  - El IVA (MVA) solo es obligatorio a partir de 50 000 kr en 12 meses.
  - Hay que llevar contabilidad y declarar los ingresos de la actividad.
- **Recomendación:**
  1. Antes de pagar, escribir a Prisjakt (prisjakt.no/information/kontakt) para preguntar si aceptan socios particulares.
  2. Registrar la empresa cuando vaya a entrar dinero de afiliados o cuando una red aprobada lo exija.
  3. Confirmar los temas fiscales con Skatteetaten.

## 6. Costes a nivel personal

| Concepto | Coste |
|---|---|
| Dominio `ektetilbud.no` | ≈ 150 NOK/año |
| Alojamiento y ejecución diaria (GitHub Pages / Actions) | 0 |
| Correo (ImprovMX, plan gratuito), analítica (GoatCounter) y boletín | 0 en las capas gratuitas |
| Registro de la empresa individual (cuando haga falta) | 2 181 NOK una sola vez |
| **Total el primer año** | **≈ 150 NOK sin empresa, ≈ 2 350 NOK con empresa** |
| Tu tiempo | ≈ 5–10 h/semana los primeros meses |

## 7. Riesgos y cómo evitarlos

- **Catálogos sin «precio antes»:** no importa; el pipeline calcula el descuento real con su propio historial.
- **Redes que rechazan el alta:** publica contenido útil primero y vuelve a pedirla (Adtraction: antes del 25-01-2027).
- **Fotos:** solo de salas de prensa de las marcas, de catálogos de afiliado o propias. Nunca las de la tienda si no eres su afiliado. La fuente queda anotada en `credito.txt`, que no se publica.
- **Tiendas molestas por salir en «descuentos falsos»:** muestra los datos con un tono neutro («su precio más bajo en 30 días fue X») y sin adjetivos. Solo se marca como falso con el førpris legal comprobado (`minimo_antes_oferta`).
- **Portada vacía:** si no se añaden chollos, la portada se queda sin ofertas cuando caducan los actuales. Publica con regularidad.
