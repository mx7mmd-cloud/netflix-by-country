# Netflix by country

A searchable list of films and TV shows on Netflix in India, UAE, Qatar, Malaysia, UK and US.
It updates itself every Saturday at about 9 am India time.

- **Update now:** Actions > Update catalogue > Run workflow.
- **Add a country:** add a line to the end of `countries.json` (two-letter code and name), then update.
- **API key:** stored as the `TMDB_API_KEY` secret under Settings > Secrets and variables > Actions.

If TMDB fails or returns a suspiciously short list, the update stops and the previous list stays up.

This product uses the TMDB API but is not endorsed or certified by TMDB. Streaming availability
comes from JustWatch. Not affiliated with Netflix.
