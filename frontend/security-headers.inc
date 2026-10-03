# Security headers, in a file because nginx does not merge them.
#
# `add_header` in a location REPLACES every add_header inherited from the server
# block rather than adding to it. The page had a Cache-Control header of its own,
# so it silently lost the lot: no CSP, no nosniff, no frame refusal — on the only
# response that is actually a document. Including this in each location is the
# only arrangement that cannot quietly stop applying.
add_header X-Content-Type-Options nosniff always;
add_header X-Frame-Options DENY always;
add_header Referrer-Policy no-referrer always;
# An invigilated exam asks for the camera, the microphone and the screen,
# so the page is allowed them — and only the page: `self` means this origin
# and nothing it embeds. Everything else stays switched off, which is what
# this header is for.
add_header Permissions-Policy "geolocation=(), payment=(), usb=(), camera=(self), microphone=(self), display-capture=(self)" always;

# Defence in depth. The Markdown renderer escapes its input and supports a fixed
# set of tags precisely so authored text cannot become markup, but that is a
# claim about code that changes, and this is one the browser enforces.
#
# Two allowances are real and worth naming. 'unsafe-inline' for styles is there
# because React writes a style attribute for every measured width — a progress
# bar, a split pane, a zoom level; it does not permit inline scripts, which is
# the part that matters. Google Fonts is an external origin: text renders in a
# system font until it arrives, so an exam hall with no route to it degrades
# rather than breaks.
add_header Content-Security-Policy "default-src 'self'; base-uri 'self'; form-action 'self'; frame-ancestors 'none'; object-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; font-src 'self' https://fonts.gstatic.com data:; img-src 'self' data: blob:; frame-src 'self' blob:; worker-src 'self' blob:; connect-src 'self' ws: wss:" always;
