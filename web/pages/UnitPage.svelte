<script>
	import { ui } from '$lib/core.svelte.js';
	import { withSel } from '$lib/selection.svelte.js';
	import { wrapSymbolInLatex } from '$lib/ui.js';
	import DetailHeader from '$components/DetailHeader.svelte';
	import UnitsTable from '$components/UnitsTable.svelte';

	let { data } = $props();
	const unit = $derived(data.unit);
</script>

<svelte:head><title>{unit.name_localized || unit.id}</title></svelte:head>

<DetailHeader
	symbolLatex={wrapSymbolInLatex(unit.symbol)}
	name={unit.name_localized || unit.id}
	kindLabel={ui('detail.unit', 'Unit')}
	crumbs={unit.breadcrumbs || []}
	tailHref={data.quantity
		? withSel('/quantity/' + encodeURIComponent(data.quantity.id))
		: null}
	tailName={unit.quantity_name_localized}
	dimLatex={data.dim_latex}
	difficulty={data.quantity ? data.quantity.difficulty : null}
/>

<UnitsTable
	units={data.units}
	tableData={data.table_data}
	siSections={data.si_prefix_sections || []}
	fixedRef={data.fixed_ref}
	quantityId={data.quantity ? data.quantity.id : ''}
/>
