# Prototipo: catálogos de afiliados → chollos reales

Sustituye a los scripts que copiaban Prisjakt y Prisradar. Lee los catálogos que dan las redes de afiliados, guarda el precio de cada producto cada día y publica solo los descuentos que son reales.

## Probarlo con datos de ejemplo

```bash
python demo/generar_feeds.py      # inventa 60 días de catálogos de 4 tiendas (solo demo)
python pipeline.py                # carga los catálogos, calcula y genera salida/index.html
python test_pipeline.py           # comprobación rápida
```

Después ejecuta `python serve.py` y abre http://localhost:8772. Sirve las mismas URLs limpias que GitHub Pages (`/om` en vez de `om.html`); abrir el archivo directamente ya no funciona.

`python demo/lag_eksempel.py` genera `salida/eksempel.html`. Es la página de ejemplo que se publica para las tiendas: datos inventados, marcada como «Eksempel», con tiendas anónimas y sin fotos ni enlaces. La portada la enlaza mientras no haya datos reales. Nunca toca `precios.db`.

## Publicar chollos a mano

Mientras no haya catálogos conectados, la portada se llena con chollos que eliges tú. Cada uno pasa por las mismas reglas que el motor automático: el precio tiene que estar al menos un 10 % por debajo del precio normal y no por encima del mínimo de esa tienda en los últimos 30 días. Si la tienda anuncia un precio anterior más alto que ese mínimo, sale también en «Rabatter som ikke er ekte».

- **Desde el ordenador:** `python nuevo_chollo.py`. Te pregunta los datos, te enseña el veredicto, lo guarda en `chollos.csv` y, si quieres, lo publica.
- **Desde el móvil:** edita `chollos.csv` en GitHub (botón del lápiz), añade una línea y pulsa «Commit changes». La web se actualiza sola en uno o dos minutos. Las líneas que no cumplen las reglas no salen; el motivo aparece en el registro de la ejecución en Actions.

Columnas: `fecha` (AAAA-MM-DD), `producto`, `tienda`, `enlace` (https), `precio`, `minimo_30d` (precio más bajo en esa tienda los últimos 30 días; míralo en el historial de precios), `precio_normal` (opcional, el precio habitual; por defecto el mínimo de 30 días), `precio_antes` (opcional, el precio anterior que anuncia la tienda), `categoria` (opcional), `imagen` (opcional, https), `afiliado` (`si` si el enlace es de afiliado: sale con la etiqueta «Reklamelenke»), `hasta` (opcional; por defecto el chollo se ve 2 días). `minimo_antes_oferta` (opcional): el precio más bajo de esa tienda en los 30 días *antes* de empezar la oferta, que es la førpris legal. Solo con este dato se marca un precio anterior como descuento falso; sin él la tarjeta muestra «Butikken oppgir −X %» sin acusar a nadie.

Apunta solo lo que hayas comprobado tú: eres responsable de lo que publicas como redacción.

**Solo tiendas que se comprueban solas** (desde el 1-12-2026). `nuevo_chollo.py` no guarda chollos de Elkjøp, NetOnNet, Biltema, Komplett ni XXL: bloquean bots y nadie se enteraría de cuándo acaba la oferta. Volverán cuando llegue su catálogo de afiliado o la API de Prisjakt.

## Fotos

La ficha de cada chollo tiene un carrusel. Sube las fotos a `salida/img/<carpeta-del-chollo>/` (por ejemplo `salida/img/sonos-beam/1.webp`, `2.webp`…): desde el ordenador, o en GitHub con «Add file → Upload files». Luego pon en la columna `imagenes` de `chollos.csv` los archivos separados por `|`: `sonos-beam/1.webp|sonos-beam/2.webp`. También valen URLs `https://` (las fotos que traen los catálogos de afiliado). La columna `nota` añade una frase tuya en noruego a la ficha.

**Ektetilbud-score** (`rating()` en `pipeline.py`, explicada en `/om#score`), en tres niveles:
- `tester`: tests con nota numérica, `medio|nota/máximo|https://...` separados por `;` (p. ej. `Tek.no|5/6|https://...;What Hi-Fi|4,5/5|https://...`). Solo medios cuyas condiciones permitan citar la nota (RTINGS no lo permite). Cuentan a partir de 2.
- `omtaler`: estrellas de compradores, `estrellas|número|tienda|https://...` (el enlace es opcional), p. ej. `4,6|320|Komplett`. Cuentan a partir de 50 opiniones, con media bayesiana (20 opiniones de 4,2).
- Nivel A (≥2 tests): nota 0-10, tests al 60 % y compradores al 40 % si los hay. Nivel B (solo opiniones): solo las estrellas. Nivel C: nada. Las estrellas siempre llevan el aviso de markedsføringsloven § 8.

Pon en la carpeta un `credito.txt` con la fuente (primera línea, quién) y el enlace (segunda línea). Es solo para nuestro registro: no se muestra en la web y `fotos.py` no lo publica. Usa solo fotos que puedas publicar: las de la sala de prensa de la marca, las del catálogo de afiliado o fotos propias. No copies las de la tienda si no eres su afiliado. Al publicar, `fotos.py` reduce cada foto a 1600 px como máximo; los originales del repositorio no cambian. No ejecutes `fotos.py` en tu ordenador: borraría los `credito.txt`. Sin fotos, la ficha muestra el icono de la categoría.

## Fotos automáticas (Open Icecat)

`fotos_auto.py` corre en CI antes de `pipeline.py`. Lee `fotos_pendientes.csv` (los chollos automáticos retenidos por no tener 3 fotos, con su `ean`, `brand` y `mpn`) y pregunta a [Open Icecat](https://icecat.biz) por el GTIN o, si no lo hay, por marca + referencia. Solo acepta la ficha si la marca coincide (y la referencia, cuando ambos lados la tienen), se queda con las fotos de producto públicas (sin logos ni fotos de ambiente), exige 3 y pone primero una sobre fondo blanco. Las descarga a `salida/img/auto/<tienda>-<producto>/n.webp` (1200 px como máximo) y añade la fila a `fotos_auto.csv` (`url,imagenes,fuente`; la fuente es el `IcecatId` y la fecha). Lo que no encuentra queda en `fotos_icecat.csv` con el motivo (no está en Icecat, de pago, la marca no lo abre, sin GTIN, sin foto sobre blanco…) y no se vuelve a preguntar hasta pasados 7 días: esa lista dice a qué marcas hay que escribir.

- **Segunda fuente, la web de la marca:** si Icecat no da 3 fotos, prueba la web oficial de la marca por su referencia (`BRAND_SOURCES`): Samsung (galería de samsung.com/no por código de modelo, sacado del `mpn` o del nombre) y Garmin (`res.garmin.com` por número de pieza `010-xxxxx-xx`). Logitech no está: sus imágenes no tienen URL por referencia. La primera foto tiene que tener todo el borde blanco, no solo las esquinas; así se descartan las infografías sobre blanco (las de The Frame de Samsung lo son todas, así que ese televisor sigue esperando).
- **Necesita el secreto `ICECAT_USER`:** el usuario gratuito de Open Icecat. Sin él, el paso no hace nada.
- **Licencia:** el aviso «AS IS» de Open Icecat está en el pie de la portada y en `/om#bilder`, y `robots.txt` cierra el paso a los rastreadores que copian contenido para entrenar IA, como pide su política de uso.
- **Probarlo en local** sin tocar el repo: importa `fotos_auto`, cambia `PENDING`, `PHOTOS`, `TRIED` e `IMG` a una carpeta temporal y usa el usuario de demostración `openicecat-live`.

## Historial de precios

La ficha dibuja el precio más bajo de cada día, hasta un año atrás, con vistas de 1 mes, 3 meses, 6 meses y 1 año. Los chollos automáticos usan `precios.db`. Los manuales usan nuestro propio registro, `precios_vistos.csv` (`fecha,producto,tienda,precio`): `nuevo_chollo.py` añade una línea cada vez que guardas un chollo, y cada vez que vuelvas a mirar un precio lo apuntas con `python precio.py` (eliges el producto de una lista, pones fecha y precio, y puede publicarlo). Acepta fechas de hasta 365 días atrás, siempre que el precio lo hayas visto tú: en la tienda, en un folleto, en un recibo o en una captura tuya. El producto y la tienda tienen que escribirse igual que en `chollos.csv`. No copies series de precios de otras webs (tampoco a mano desde Prisjakt). No hay fuente legal gratuita de precios pasados: el historial crece desde que empezamos a registrar. La vía con licencia prevista es la API de socios de Prisjakt (ver `PLAN.md`, punto 4).

## Prisvakt (precios automáticos)

`prisvakt.py` lee cada mañana el precio de los productos de `prisvakt.csv` (una URL por línea) directamente de la ficha de la tienda, a partir de sus datos schema.org. Lo guarda como un catálogo más en `feeds/<día>/<tienda>.csv`, y `pipeline.py` lo mete en `precios.db`. Con 14 días de historial salen solos los chollos; con 30 días, los descuentos falsos.

- **Respeta a las tiendas:** cumple `robots.txt`, se identifica como EktetilbudBot, espera 5 s entre peticiones, lee cada tienda una vez al día y para si la tienda responde 403/429.
- **Tiendas permitidas (condiciones revisadas el 29-11-2026):** Power, Zalando, Kjell & Company, Jula, Intersport, Sport 1, Outnorth y Lyko.
- **No añadir nunca:**
  - Elkjøp, NetOnNet, Biltema y Komplett, porque bloquean bots, y XXL, que desde el 11-12-2026 bloquea los servidores de GitHub;
  - Fjellsport, Clas Ohlson, Kicks e IKEA, porque sus condiciones prohíben copiar la información de producto.
- **Qué no se guarda:** ni fotos ni descripciones de las tiendas. Solo el nombre, la marca, el precio, el precio tachado si lo hay, el EAN, la referencia del fabricante (`mpn`) y el stock. Los productos con tallas se guardan con una clave sintética por URL (empieza por 98), pero también con el GTIN real de una de sus tallas (columna `product_GTIN`), que es lo que usa `fotos_auto.py`.
- **Tamaño de la lista:** unos 25 productos por tienda. Una selección pequeña, no el catálogo entero (derecho sui generis de bases de datos de la UE).
- **Cómo lee el precio:** igual que PriceBuddy, por estrategias.
  1. El bloque JSON-LD de schema.org.
  2. Si no lo hay, un objeto `offers` con el mismo formato metido en el estado de la app, como en Lyko.
  - La disponibilidad sigue schema.org: preventa, bajo pedido, agotado y descatalogado no cuentan como «en stock».
- **Aviso de fallos:** si una tienda da menos de la mitad de sus precios, o responde 403/429, el workflow muestra un aviso (`::warning::`) en la ejecución de GitHub Actions.
- **Añadir un producto:** pega su URL en `prisvakt.csv`. Si la página no trae datos schema.org con precio en NOK, el log dirá «sin precio legible».

## Descubrir productos nuevos

`descubrir.py` corre los lunes, en la primera ejecución del workflow y antes de la prisvakt. Mira lo que cada tienda permitida está empujando y renueva `prisvakt.csv` solo, para que puedan salir chollos nuevos sin que nadie añada URLs.

- **De dónde saca los productos:** portada y páginas de ofertas de Zalando, XXL, Jula, Intersport, Sport 1, Lyko y Kjell. Outnorth carga sus productos con JavaScript, así que conserva su lista fija. En Power, su lista «populære akkurat nå» (`/api/v2/recs/home`, permitida por su `robots.txt`).
- **Reglas de rotación, lentas a propósito:** un producto necesita semanas de historial para poder ser chollo.
  - Como mucho `CAP` (25) productos por tienda.
  - Como mucho `MAX_SWAP` (5) altas nuevas por tienda y semana.
  - **Nunca sale:** un producto con menos de `MIN_AGE` (30) días en la lista, uno que haya cambiado de precio en las últimas 3 semanas o uno que sea un chollo a mano.
  - **Sale primero:** lo que lleve 3 semanas sin moverse.
- **Antes de añadir un producto, comprueba que la prisvakt puede leer su ficha** (precio y stock). Lo nuevo se apunta con la fecha en la columna `desde`.
- **Mismas reglas que la prisvakt:** `robots.txt`, nuestro User-Agent y 5 s entre peticiones.

## Seguimiento de los chollos a mano

`seguimiento.py` corre cada día en el workflow, antes de `pipeline.py`. Lee el precio y el stock de hoy de cada chollo de `chollos.csv` en su propia ficha, con las reglas de la prisvakt: solo tiendas que lo permiten, `robots.txt`, nuestro User-Agent, pausa entre peticiones y una vez al día.

- Guarda cada comprobación en `seguimiento.csv` (`fecha,producto,tienda,precio,stock`) y añade el precio a `precios_vistos.csv`, así que el gráfico de la ficha crece solo.
- `pipeline.editor()` usa la última comprobación de cada chollo:
  - **Si el precio sube más de un 1 % o se agota**, el chollo acaba el día anterior y pasa a gris aunque su `hasta` fuera más tarde.
  - **Si llega el `hasta` y el precio se mantiene**, lo alarga día a día, como mucho `MAX_EXTEND` (30) días.
- **Un chollo solo sigue activo mientras alguien lo vea a su precio:** acaba `FRESH_DAYS` (3) días después del último avistamiento. Cuentan el día en que se añadió, la comprobación diaria y cualquier precio apuntado con `precio.py`.
- **Elkjøp, NetOnNet y las demás tiendas que bloquean bots** no se comprueban solas, así que sus chollos se mantienen apuntando el precio con `python precio.py` al menos cada 3 días. Si no, pasan solos a gris.
- **Dos ejecuciones al día** (05:00 y 13:00 UTC), por si GitHub retrasa la primera. Cada página se lee una sola vez al día.
- **Gris a medianoche:** el navegador decide si un chollo ha acabado con la fecha de hoy en Oslo, aunque la página no se haya reconstruido todavía.

## Telegram

`telegram.py` publica en el canal de Telegram cada chollo nuevo de la web, hasta 3 por ejecución, justo después del despliegue. Si un chollo baja de precio, lo vuelve a publicar. Lo ya publicado queda en `telegram_publicados.txt`, que el workflow guarda en el repo.

Configuración (una vez):
1. En Telegram, crea un canal público (por ejemplo @ektetilbud).
2. Habla con @BotFather, crea un bot con `/newbot` y copia el token.
3. Añade el bot como administrador del canal, con permiso para publicar.
4. En GitHub: Settings → Secrets and variables → Actions → New repository secret. Crea `TELEGRAM_TOKEN` (el token) y `TELEGRAM_CHAT` (`@ektetilbud`). El token no va nunca en el repo.

Sin esos secretos, `python telegram.py` solo enseña lo que publicaría.

## Modo claro y oscuro

La web sigue el modo del sistema. El botón sol/luna del menú lo cambia y la elección se guarda en el navegador (localStorage, sin cookies). `salida/tema.js` la aplica antes de pintar la página.

## Archivos

| Archivo | Qué hace |
|---|---|
| `pipeline.py` | Carga los catálogos en `precios.db`, calcula los chollos y los descuentos falsos y genera la página |
| `plantilla.html` | Diseño de la página; el pipeline mete los datos donde pone `/*DATA*/null` (un bloque JSON, sin código) |
| `salida/app.js` | Lógica de la página e iconos (los de Lucide que usamos, metidos en `ICONS`), servidos desde la propia web: la política CSP solo permite scripts propios. GoatCounter (`salida/count.js`, copia del script oficial) envía a `https://ivatormar.goatcounter.com`, permitido en `connect-src`. Para no contar tus propias visitas, abre https://ektetilbud.no/#toggle-goatcounter una vez en cada navegador |
| `salida/robots.txt`, `salida/sitemap.xml`, `salida/og.png`, `salida/favicon.svg` | SEO y vista previa al compartir. Si añades una página nueva, añádela al sitemap y copia las etiquetas `og:` del `<head>` |
| `salida/fonts.css`, `salida/fonts/` | Fuentes servidas desde la propia web (sin Google Fonts, que enviaba la IP del visitante a Google) |
| `test_pipeline.py` | Prueba un chollo real, un descuento falso y filas inválidas |
| `demo/` | Productos y generador de catálogos inventados. Con catálogos reales no hace falta |

## Con catálogos reales

1. Borra la carpeta `feeds/` de la demo y el archivo `precios.db`.
2. Cada día, descarga los catálogos en `feeds/AAAA-MM-DD/<tienda>.xml` (formato Adtraction o Partner-ads) o `<tienda>.csv` (formato Awin).
3. Ejecuta `python pipeline.py`. Los días que ya cargó los salta.

**`precios.db` es el historial de precios: no lo borres.** Ahí está todo el valor del proyecto.

Desde el 6-12-2026 `precios.db` no está en git: con catálogos enteros pasaría del límite de 100 MB de GitHub. El workflow la guarda cifrada (AES-256, clave en el secreto `DB_KEY`) en la release `prishistorikk` como `precios-AAAA-MM-DD-HHMM.db.gz.enc`, conserva las 14 copias más recientes y al empezar descarga la última. Si no puede recuperarla, el run se para, para no guardar nunca una base vacía encima del historial. **Guarda `DB_KEY` también en tu gestor de contraseñas: sin ella las copias no se pueden leer.** Para tener una copia en local, descarga la última de la release y ejecuta `openssl enc -d -aes-256-cbc -pbkdf2 -in precios-….db.gz.enc | gunzip > precios.db` (pide la clave).

**Solo se guardan los cambios** (desde el 8-12-2026). Cada fila de la tabla `offer` es un tramo: la tienda vendió el producto todos los días de `day` a `last` con el mismo precio, el mismo precio anterior y el mismo stock. Un cambio, o un día en que el producto no sale en el catálogo, abre una fila nueva. Así se sigue sabiendo qué días se vio cada producto, y la regla de 25 de 30 días para los descuentos falsos no cuenta los huecos. La URL de la fila es la última vista. La vista temporal `daily` (la crea `connect()`) devuelve una fila por producto, tienda y día, como la tabla de antes, y es la que leen `score()`, `presale_low()` y `descubrir.py`. Una copia con el formato viejo (una fila por día) se convierte sola la primera vez que `connect()` la abre: comprueba que salen los mismos días y, si no, para el run sin tocar nada.

**Filtro de los catálogos de afiliado** (las tiendas de `fuentes.json`, desde el 8-12-2026; las de prisvakt no se filtran). Un producto solo entra si cumple todo esto:
- tiene EAN de verdad, porque sin él Icecat no encuentra las 3 fotos;
- está en stock;
- cuesta al menos `MIN_PRICE` (200 kr);
- es de nuestras categorías: las de `CATS` menos «Jul», o una palabra de `EXTRA` (electrónica, herramientas, deporte y outdoor, belleza).

Para cargar entera una tienda, sin el filtro de categoría, añádela a `WHOLE`. Cada catálogo deja en el run un aviso «Filtro <tienda>» con cuántos productos entran y las categorías que más se quedan fuera, para ajustar `EXTRA`.

Los catálogos de Partner-ads (`<produkter><produkt>`) se leen con el mismo lector XML; sus campos están en `PARTNERADS`. Los productos sin EAN reciben un identificador sacado de su URL (empieza por 98) y el filtro los deja fuera. Partner-ads sirve cada catálogo una vez al día, así que `descargar_feeds.py` se salta las tiendas ya cargadas hoy. Las fotos del catálogo no se pueden guardar ni cachear: hay que cargarlas desde la web del anunciante.

Los nombres de columna se han escrito según la documentación de Adtraction y Awin. Compruébalos con el primer catálogo real; están en `FIELDS`, al principio de `pipeline.py`.

## Publicarlo (GitHub Pages, gratis)

`.github/workflows/diario.yml` se ejecuta cada mañana y con cada push a `main`. Pasa los tests, descarga los catálogos (`descargar_feeds.py`), actualiza el historial y la página (`pipeline.py`), busca fotos en Open Icecat para los chollos automáticos que esperan (`fotos_auto.py`), reduce las fotos y quita los `.txt` de la copia publicada (`fotos.py`), guarda `precios.db` cifrada en la release `prishistorikk` y los CSV en el repositorio, y publica la carpeta `salida/`.

1. Crea un repositorio en GitHub con el contenido de esta carpeta. Antes, borra `precios.db` para que no se mezclen los datos de la demo.
2. En GitHub, ve a Settings → Pages → Source y elige «GitHub Actions». Crea el secreto `DB_KEY` con una clave larga al azar.
3. Por cada tienda:
   - añade una línea en `fuentes.json`
   - añade un *secret* en Settings → Secrets → Actions con la URL del catálogo (por ejemplo `FEED_KOMPLETT`); esa URL lleva tu token y no debe ir en el código
   - añade una línea `FEED_...` en el bloque `env` del workflow
4. Pulsa «Run workflow» la primera vez. Después corre solo cada día y cada vez que subes cambios.
5. Contacto: kontakt@ektetilbud.no, reenviado con ImprovMX (plan gratuito, solo recibe). Registros MX y SPF en Norgesdomene.
6. Dominio propio: en Settings → Pages → Custom domain, y un registro CNAME en tu proveedor del `.no`.

## Reglas

- **Chollo real:** precio al menos un 10 % por debajo de la mediana del mejor precio de los últimos 90 días y que sea el más bajo de los últimos 30 días. Hacen falta al menos 14 días de historial.
- **Chollo real sin historial (førpris):** en las tiendas de `FORPRIS` (Power, Kjell, XXL y Proshop), el precio tachado es por ley el más bajo de los 30 días antes de la campaña (prisopplysningsforskriften § 9a); en Power, Kjell y XXL lo dicen sus propias fichas (comprobado el 5-12-2026). Proshop entró el 14-12-2026 por decisión del dueño del proyecto: sus fichas dicen «Ord. pris», sin mencionar los 30 días, así que sus chollos automáticos solo salen si vimos su precio antes de la campaña (`FORPRIS_SEEN`); hay que comprobarlo con su catálogo cuando tengamos 30 días (hacia el 10-01-2027). Si el precio de hoy está al menos un 10 % por debajo, es chollo desde el primer día, salvo que hayamos visto un precio más bajo antes de la campaña. Lyko no vale: su tachado es el precio «sin combo». Para añadir una tienda, comprueba primero qué significa su precio tachado.
- **3 fotos o no se publica:** un chollo automático solo sale con al menos `MIN_PHOTOS` (3) fotos en `fotos_auto.csv` (`url,imagenes`; la URL es la de la ficha, como en `prisvakt.csv`, y las imágenes van como en `chollos.csv`). Los que esperan fotos se apuntan en `fotos_pendientes.csv` en cada ejecución. Un producto que ya es chollo a mano sale una sola vez, como chollo a mano.
- **Enlaces:** los chollos de la prisvakt enlazan directamente a la tienda, sin «Reklamelenke»; los de catálogos de afiliado sí lo llevan.
- **Descuento falso:** el «precio antes» que anuncia la tienda es más alto que el precio más bajo que ella misma cobró en los 30 días previos al inicio de la oferta (regla de *førpris*).
- **Temperatura:** misma fórmula que en Chollos Nórdicos (descuento real, ahorro en coronas y número de tiendas).

Las fotos de la demo salen de la captura anterior. Los catálogos reales traen las fotos de la propia tienda.
