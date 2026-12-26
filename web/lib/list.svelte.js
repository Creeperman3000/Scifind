import { getJSON } from '$lib/core.svelte.js';

/** Appended items live in local $state because load data is not deeply reactive. */
export function createListState(getData, apiPath, pagePath) {
	let extra = $state([]);
	let pagination = $state(null);

	$effect(() => {
		const data = getData();
		extra = [];
		pagination = data.data.pagination;
	});

	const pagePathFinal = pagePath || apiPath.replace('/api', '');
	const nextQuery = () => {
		const data = getData(), p = pagination;
		if (!p || p.page >= p.total_pages) return null;
		const sp = new URLSearchParams(data.query);
		sp.set('page', String(p.page + 1));
		return sp.toString();
	};

	return {
		get extra() { return extra; },
		get pagination() { return pagination; },
		get nextHref() {
			const qs = nextQuery();
			return qs && apiPath + '?' + qs;
		},
		get nextPageHref() {
			const qs = nextQuery();
			return qs && pagePathFinal + '?' + qs;
		},
		loadMore: async (href) => {
			const more = await getJSON(href, {});
			extra = [...extra, ...more.items];
			pagination = more.pagination;
		}
	};
}
