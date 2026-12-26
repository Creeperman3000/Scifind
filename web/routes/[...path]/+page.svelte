<script>
	import FormulaPage from '$pages/FormulaPage.svelte';
	import QuantityPage from '$pages/QuantityPage.svelte';
	import ConstantPage from '$pages/ConstantPage.svelte';
	import UnitPage from '$pages/UnitPage.svelte';
	import FormulasPage from '$pages/FormulasPage.svelte';
	import QuantitiesPage from '$pages/QuantitiesPage.svelte';
	import SearchPage from '$pages/SearchPage.svelte';
	import CreatePage from '$pages/CreatePage.svelte';

	let { data } = $props();
</script>

{#if data.kind === 'formulas'}
	<FormulasPage {data} />
{:else if data.kind === 'quantities'}
	<QuantitiesPage {data} />
{:else if data.kind === 'search'}
	<SearchPage {data} />
{:else if data.kind === 'create'}
	<CreatePage />
{:else if data.kind === 'formula'}
	<FormulaPage data={data.payload} />
{:else if data.kind === 'quantity'}
	<QuantityPage data={data.payload} />
{:else if data.kind === 'constant'}
	<ConstantPage data={data.payload} />
{:else}
	<UnitPage data={data.payload} />
{/if}
