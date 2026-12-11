const CACHE_NAME = "clothshop-shipper-v1";
const PRECACHE_URLS = [
	"/assets/omni_retail/shipper/manifest.json",
	"/assets/omni_retail/shipper/icon-192.png",
	"/assets/omni_retail/shipper/icon-512.png",
];

self.addEventListener("install", (event) => {
	event.waitUntil(
		caches
			.open(CACHE_NAME)
			.then((cache) => cache.addAll(PRECACHE_URLS))
			.catch(() => {})
	);
	self.skipWaiting();
});

self.addEventListener("activate", (event) => {
	event.waitUntil(
		caches.keys().then((keys) =>
			Promise.all(keys.filter((k) => k !== CACHE_NAME).map((k) => caches.delete(k)))
		)
	);
	self.clients.claim();
});

self.addEventListener("fetch", (event) => {
	const req = event.request;
	if (req.method !== "GET") return;
	const url = new URL(req.url);
	// Never cache API calls or dynamic pages — always fetch fresh data from ERPNext
	if (url.pathname.startsWith("/api/") || url.pathname === "/shipper" || url.pathname === "/login") {
		return;
	}
	if (url.pathname.startsWith("/assets/omni_retail/shipper/")) {
		event.respondWith(
			caches.match(req).then((cached) => cached || fetch(req))
		);
	}
});
