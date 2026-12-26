<script>
	import { ui } from '$lib/core.svelte.js';
	import { selection, withSel } from '$lib/selection.svelte.js';
	import Katex from './Katex.svelte';

	let {
		kind = 'formula',
		id,
		href = null,
		latex = '',
		symbol = '',
		name = '',
		relation = ''
	} = $props();

	const link = $derived(
		withSel(
			href ||
				'/' +
					(kind === 'quantity' ? 'quantity' : 'formula') +
					'/' +
					encodeURIComponent(id)
		)
	);
	const selectable = $derived(kind === 'quantity' || kind === 'formula');
	const selected = $derived.by(() => {
		if (!selectable) return false;
		return (kind === 'quantity' ? selection.getQ() : selection.getF()).indexOf(id) !== -1;
	});
	const CARD = [
		'formula-card relative flex flex-col overflow-hidden rounded-lg border border-border',
		'transition-shadow duration-200 hover:shadow-sm'
	].join(' ');
	const EQN = [
		'formula-eqn flex min-h-[2.6em] flex-1 items-center justify-center border-b',
		'border-border pb-3 mb-[10px] text-center text-[1.1rem] text-text'
	].join(' ');

	function onCheck(e) {
		e.preventDefault();
		e.stopPropagation();
		selection.toggleId(kind === 'quantity' ? 'quantity' : 'formula', id, selection.itemName(id, e.currentTarget));
	}
</script>

<div class={CARD}>
	{#if selectable}
		<button
			type="button"
			class="select-check"
			aria-pressed={selected}
			aria-label={ui('tooltip.select_mode', 'Select')}
			title={ui('tooltip.select_mode', 'Select')}
			onclick={onCheck}
		>
			<span class="box" aria-hidden="true"></span>
		</button>
	{/if}
	<a href={link} class="flex h-full flex-col p-4 text-inherit no-underline hover:no-underline">
		<div class={EQN}>
			<Katex tex={latex || symbol} display />
		</div>
		<div class="formula-name mt-auto text-center text-md text-accent">{name || id}</div>
		{#if relation}
			<div class="formula-relation-label mt-1 text-center text-xs text-text-secondary">
				{relation}
			</div>
		{/if}
	</a>
</div>
