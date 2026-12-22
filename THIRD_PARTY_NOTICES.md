# Third-party notices

Two JavaScript libraries are included in `workfriend/static/vendor`. They are the published npm files with only the trailing source-map comment removed.

| Library | Version | Licence | Used for | Source |
|---|---|---|---|---|
| `@dagrejs/dagre` | 3.1.5 | MIT (`LICENSE.dagre.txt`) | Ordering steps left to right | https://github.com/dagrejs/dagre |
| `libavoid-js` (Adaptagrams libavoid) | 0.5.0 | LGPL-2.1 or later (`LICENSE.libavoid.txt`) | Routing connectors around boxes | https://github.com/Aksem/libavoid-js, https://github.com/mjwybrow/adaptagrams |

libavoid is loaded at runtime as separate files (`libavoid.js`, `libavoid.wasm`), so you can replace them with your own build. If you redistribute this app, keep the notices and check that LGPL terms suit your use.
