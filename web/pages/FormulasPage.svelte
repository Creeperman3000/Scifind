<script>
	import { ui } from '$lib/core.svelte.js';
	import { filterState } from '$lib/filters.svelte.js';
	import { createListState } from '$lib/list.svelte.js';
	import FormulaCard from '$components/FormulaCard.svelte';
	import LoadMoreBar from '$components/LoadMoreBar.svelte';

	let { data } = $props();
	const GRID = [
		'formula-grid grid grid-cols-[repeat(auto-fill,minmax(280px,1fr))] gap-4',
		'[&>*]:[content-visibility:auto] [&>*]:[contain-intrinsic-size:auto_160px]'
	].join(' ');
	const relationLabel = (f) =>
		f.relation_type ? ui('relation.' + f.relation_type, f.relation_type) : '';

	// Feed the sidebar's sort menu with this payload's sort context.
	$effect(() => {
		void data;
		filterState.setSortContext(data.data);
	});

	const list = createListState(() => data, '/api/formulas', '/formulas');
	const items = $derived([...data.data.items, ...list.extra]);
</script>

<svelte:head><title>{data.data.heading}</title></svelte:head>

<h2 class="mb-4 min-h-[24.95px] text-[1.3rem] leading-[24.95px] text-text">{data.data.heading}</h2>

{#if items.length}
	<div class={GRID} data-list-container>
		{#each items as f (f.id)}
			<FormulaCard
				kind="formula"
				id={f.id}
				latex={f.latex}
				name={f.name}
				relation={relationLabel(f)}
			/>
		{/each}
	</div>
	<LoadMoreBar
		pagination={list.pagination}
		nextHref={list.nextHref}
		nextPageHref={list.nextPageHref}
		onloadmore={list.loadMore}
	/>
{:else}
	<p class="text-text">{ui('detail.formulas_no_results', 'No formulas found.')}</p>
{/if}
