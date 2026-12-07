"""
Product catalogue
=================

The wide, cheap layer under the radar: every product the collectors find, kept in
``data/catalog/catalog.db`` (``tools.catalog.db``).

* ``feed``      - the radar's own scans (Shopify stores, Amazon lists, TikTok Shop top lists) write here too
* ``importer``  - one-off import of the radar history that existed before the catalogue
* ``shopify_discovery`` / ``shopify_crawler`` - new Shopify stores (Tranco list + DNS) and their public catalogues
* ``worker``    - runs the collectors in turn (``python -m tools.catalog.worker``)
* ``stats``     - counts per source, category and store (``python -m tools.catalog.stats``)

Amazon and TikTok Shop rows are internal signals (``public = 0``): they never leave the server in
the catalogue API or an export.
"""
