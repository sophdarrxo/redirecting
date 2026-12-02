"""A small made-up store, used by the "Load sample data" switch.

Kept in code so the app has no data files to lose when it is uploaded.
"""

LIVE_URLS = [
    "https://www.harbourhome.example/",
    "https://www.harbourhome.example/c/1001/1/kitchen-dining.html",
    "https://www.harbourhome.example/c/1002/1/bedroom.html",
    "https://www.harbourhome.example/c/1003/1/outdoor-living.html",
    "https://www.harbourhome.example/c/1004/1/clearance.html",
    "https://www.harbourhome.example/b/2001/1/marlow-co.html",
    "https://www.harbourhome.example/b/2002/1/saltwater-ceramics.html",
    "https://www.harbourhome.example/b/2003/1/north-coast-linen.html",
    "https://www.harbourhome.example/p/5001/stoneware-dinner-plate.html",
    "https://www.harbourhome.example/p/5002/linen-napkins-set-of-4.html",
    "https://www.harbourhome.example/p/5003/oak-serving-board---large.html",
    "https://www.harbourhome.example/p/5004/salt-pepper-grinder-set.html",
    "https://www.harbourhome.example/p/5005/ceramic-pour-over-preorder---eta-march.html",
    "https://www.harbourhome.example/p/5006/woolen-throw-blanket.html",
    "https://www.harbourhome.example/p/5007/outdoor-lantern.html",
    "https://www.harbourhome.example/p/5008/bamboo-bath-mat.html",
    "https://www.harbourhome.example/p/5009/cotton-quilt-cover-queen.html",
    "https://www.harbourhome.example/p/5010/enamel-mug.html",
    "https://www.harbourhome.example/p/5011/gift-card.html",
    "https://www.harbourhome.example/p/5012/herb-planter-trio.html",
    "https://www.harbourhome.example/p/5013/candle-making-kit.html",
    "https://www.harbourhome.example/g/3001/about-us.html",
    "https://www.harbourhome.example/g/3002/shipping-returns.html",
    "https://www.harbourhome.example/g/3003/stockists.html",
    "https://www.harbourhome.example/g/3004/privacy-policy.html",
    "https://www.harbourhome.example/blog/9001/how-to-care-for-linen.html",
    "https://www.harbourhome.example/blog/9002/styling-a-small-balcony.html",
    "https://www.harbourhome.example/Basket",
    "https://www.harbourhome.example/Member/SignIn",
]

STAGING_URLS = [
    "https://harbour-home-staging.example/collections/kitchen-and-dining",
    "https://harbour-home-staging.example/collections/bedroom",
    "https://harbour-home-staging.example/collections/outdoor-living",
    "https://harbour-home-staging.example/collections/marlow-and-co",
    "https://harbour-home-staging.example/collections/saltwater-ceramics",
    "https://harbour-home-staging.example/collections/new-arrivals",
    "https://harbour-home-staging.example/collections/candle-making-kit",
    "https://harbour-home-staging.example/products/stoneware-dinner-plate",
    "https://harbour-home-staging.example/products/linen-napkins-set-of-4",
    "https://harbour-home-staging.example/products/oak-serving-board-large",
    "https://harbour-home-staging.example/products/salt-and-pepper-grinder-set",
    "https://harbour-home-staging.example/products/ceramic-pour-over",
    "https://harbour-home-staging.example/products/wool-throw-blanket",
    "https://harbour-home-staging.example/products/bamboo-bath-mat",
    "https://harbour-home-staging.example/products/cotton-quilt-cover-queen",
    "https://harbour-home-staging.example/products/enamel-mug",
    "https://harbour-home-staging.example/products/gift-card",
    "https://harbour-home-staging.example/products/rattan-pendant-light",
    "https://harbour-home-staging.example/pages/about-us",
    "https://harbour-home-staging.example/pages/shipping-and-returns",
    "https://harbour-home-staging.example/pages/contact",
    "https://harbour-home-staging.example/policies/privacy-policy",
    "https://harbour-home-staging.example/blogs/journal/how-to-care-for-linen",
    "https://harbour-home-staging.example/blogs/journal/styling-a-small-balcony",
]

LIVE_IMAGES = [
    "https://www.harbourhome.example/resources/img/A1/10001.jpg",
    "https://www.harbourhome.example/resources/img/B2/10002.JPG",
    "https://www.harbourhome.example/resources/img/C3/10003.jpeg",
    "https://www.harbourhome.example/resources/img/D4/10004.png",
    "https://www.harbourhome.example/resources/img/E5/10005.png",
    "https://www.harbourhome.example/resources/img/F6/10006.jpg",
    "https://static.oldplatform.example/resources/img/A1/10007.jpg",
    "https://www.harbourhome.example/resources/img/H8/10008.webp",
]

STAGING_IMAGES = [
    "https://cdn.shopify.com/s/files/1/0000/0000/0000/files/10001.jpg?v=1700000000",
    "https://cdn.shopify.com/s/files/1/0000/0000/0000/files/10002.jpg?v=1700000000",
    "https://cdn.shopify.com/s/files/1/0000/0000/0000/files/10003.jpg?v=1700000000",
    "https://cdn.shopify.com/s/files/1/0000/0000/0000/files/10004.png?v=1700000000",
    "https://cdn.shopify.com/s/files/1/0000/0000/0000/files/10006_3f2a1b4c-9d8e-4f70-a1b2-c3d4e5f60718.jpg?v=1700000000",
    "https://cdn.shopify.com/s/files/1/0000/0000/0000/files/10007.jpg?v=1700000000",
    "https://cdn.shopify.com/s/files/1/0000/0000/0000/files/10008.webp?v=1700000000",
    "https://cdn.shopify.com/s/files/1/0000/0000/0000/files/hero-banner.jpg?v=1700000000",
]

# (Redirect from, Redirect to), with deliberate mistakes for the checker to find.
REDIRECT_MAP = [
    ("/p/5001/stoneware-dinner-plate.html", "/products/stoneware-dinner-plate"),
    ("/P/5001/Stoneware-Dinner-Plate.html", "/products/stoneware-dinner-plate"),
    ("/p/5002/linen-napkins-set-of-4.html", "/products/linen-napkins"),
    ("/c/1002/1/bedroom.html", "/collections/bedroom"),
    ("/g/3001/about-us.html", "#VALUE!"),
    ("https://www.harbourhome.example/g/3004/privacy-policy.html", "/policies/privacy-policy"),
    ("/old-sale", "/c/1002/1/bedroom.html"),
    ("/collections/bedroom", "/collections/bedroom"),
    ("/resources/img/A1/10001.jpg", "/s/files/1/0000/0000/0000/files/10001.jpg"),
    ("/cart/old", "/cart"),
    ("/b/2002/1/saltwater-ceramics.html", "/collections/saltwater-ceramics"),
    ("", "/pages/contact"),
]

# (URL, status code, redirect target): what a crawl of the old site reports.
STATUS_ROWS = [
    ("https://www.harbourhome.example/", 200, ""),
    ("https://www.harbourhome.example/c/1002/1/bedroom.html", 200, ""),
    ("https://www.harbourhome.example/p/5010/enamel-mug.html", 200, ""),
    ("https://www.harbourhome.example/old-kitchen", 301, "https://www.harbourhome.example/c/1001/1/kitchen-dining.html"),
    ("https://www.harbourhome.example/promo", 302, "https://www.harbourhome.example/old-kitchen"),
    ("https://www.harbourhome.example/p/4001/enamel-cup.html", 301, "https://www.harbourhome.example/p/5010/enamel-mug.html"),
    ("https://www.harbourhome.example/sale", 301, "https://www.harbourhome.example/c/1004/1/clearance.html"),
    ("https://www.harbourhome.example/p/4002/outdoor-living.html", 301, "https://www.harbourhome.example/"),
    ("https://www.harbourhome.example/p/4003/discontinued-vase.html", 301, "https://www.harbourhome.example/"),
    ("https://www.harbourhome.example/p/4004/gift-card-old.html", 301, "https://www.harbourhome.example/p/4999/gift-voucher.html"),
    ("https://www.harbourhome.example/p/4999/gift-voucher.html", 404, ""),
    ("https://www.harbourhome.example/find-a-stockist", 301, "https://maps.example/harbour-home"),
    ("https://www.harbourhome.example/loop-a", 301, "https://www.harbourhome.example/loop-b"),
    ("https://www.harbourhome.example/loop-b", 301, "https://www.harbourhome.example/loop-a"),
    ("https://www.harbourhome.example/p/4200/oak-serving-board-large.html", 404, ""),
    ("https://www.harbourhome.example/p/4201/wool-throw-blankets.html", 404, ""),
    ("https://www.harbourhome.example/p/4202/retired-teapot.html", 404, ""),
    ("https://www.harbourhome.example/p/5006/woolen-throw-blanket.html", 500, ""),
]
