<script>
	import { selection } from '$lib/selection.svelte.js';
	import { ui, overlays } from '$lib/core.svelte.js';
	import DetailHeader from '$components/DetailHeader.svelte';
	import CopyMenu from '$components/CopyMenu.svelte';
	import Icon from '$components/Icon.svelte';
	import FormulaCard from '$components/FormulaCard.svelte';
	import Katex from '$components/Katex.svelte';
	import DescriptionParas from '$components/DescriptionParas.svelte';
	import { copySqlBlock, htmlTexParts } from '$lib/ui.js';

	let { data } = $props();
	const formula = $derived(data.formula);
	const latex = $derived(data.latex || '');
	const qtyDetailHtml = (item) =>
		' ' +
		(item.name_html || '') +
		(item.name_html ? ' ' : '') +
		(item.paren_html || '');
	const unitLatex = (item) => item.default_unit_symbol_latex;
	const unitHtml = (item) => ' ' + (item.default_unit_html || '');
	let sqlCloseBtn = $state(null);

	const TH = 'border border-border bg-bg-secondary px-2.5 py-1.5 pr-7 text-left font-semibold';
	const TH_NOWRAP =
		'whitespace-nowrap border border-border bg-bg-secondary px-2.5 py-1.5 pr-7 text-left font-semibold';
	const TD = 'border border-border px-2.5 py-1.5 pr-7 text-left';
	const TD_NOWRAP = 'whitespace-nowrap border border-border px-2.5 py-1.5 pr-7 text-left';
	const GRID = [
		'formula-grid grid grid-cols-[repeat(auto-fill,minmax(280px,1fr))] gap-4',
		'[&>*]:[content-visibility:auto] [&>*]:[contain-intrinsic-size:auto_160px]'
	].join(' ');
	const MODAL_CONTENT = [
		'modal-content relative flex max-h-[90vh] w-full max-w-[900px] flex-col',
		'overflow-y-auto rounded-xl border border-border bg-bg p-7 shadow-lg'
	].join(' ');
	const CLOSE_BTN = [
		'formula-copy-btn absolute top-3 right-3 inline-flex h-8 w-8 cursor-pointer',
		'items-center justify-center rounded-md border-0 bg-bg-tertiary',
		'text-text hover:bg-border'
	].join(' ');
	const SQL_COPY = [
		'formula-copy-btn absolute top-2 right-2 inline-flex h-7 w-7 cursor-pointer',
		'items-center justify-center rounded-sm border-0 bg-bg-tertiary',
		'text-text-secondary hover:bg-border hover:text-text'
	].join(' ');
	const SQL_PRE = [
		'min-h-[60px] whitespace-pre-wrap py-4 pr-14 pl-4 font-mono',
		'text-sm text-text [overflow-wrap:anywhere]'
	].join(' ');

	$effect(() => {
		if (overlays.formulaSql && sqlCloseBtn) sqlCloseBtn.focus();
	});
</script>

<svelte:head><title>{formula.name}</title></svelte:head>

{#snippet htmlTex(html)}
	{#each htmlTexParts(html) as p}{#if p.tex}<Katex tex={p.s} />{:else}{@html p.s}{/if}{/each}
{/snippet}

{#snippet sqlBlock(titleKey, titleFallback, id, text, titleId)}
	<h3 id={titleId} class="mb-2 text-[1rem] tracking-[0.05em] text-text-secondary">
		{ui(titleKey, titleFallback)}
	</h3>
	<div class="sql-block relative mb-4 rounded-lg bg-bg-secondary">
		<button
			class={SQL_COPY}
			type="button"
			title={ui('tooltip.copy', 'Copy')}
			onclick={(e) => copySqlBlock(e.currentTarget)}
		>
			<Icon name="copy" size={16} />
		</button>
		<pre id={id} class={SQL_PRE}>{text}</pre>
	</div>
{/snippet}

<DetailHeader
	name={formula.name}
	kindLabel={ui('detail.formula', 'Formula')}
	crumbs={formula.breadcrumbs || []}
	base="/formulas"
	dimLatex={data.dim_latex}
	difficulty={formula.difficulty}
/>

<div class="formula-box relative my-3 rounded-lg bg-bg-secondary px-10 py-5 text-center text-[1.4em]">
	<div id="formula-math"><Katex tex={latex} display /></div>
	<span id="formula-tex" class="hidden">{latex}</span>
	<span id="formula-unicode" class="hidden">{data.latex_unicode}</span>
	<CopyMenu showSql />
</div>

<DescriptionParas text={formula.description} />

{#if data.detail_items && data.detail_items.length}
	<div class="detail-section mb-5">
		<h3 class="mb-2 text-[1rem] tracking-[0.05em] text-text-secondary">
			{ui('detail.quantities', 'Quantities')}
		</h3>
		<table class="var-table has-select w-full border-collapse text-lg">
			<colgroup><col class="var-c1 w-px" /><col class="var-c2" /></colgroup>
			<thead>
				<tr>
					<th class={TH_NOWRAP}>{ui('detail.quantity', 'Quantity')}</th>
					<th class={TH}>{ui('detail.default_unit', 'Default Unit')}</th>
				</tr>
			</thead>
			<tbody>
				{#each data.detail_items as item, i (i)}
					<tr>
						<td class={TD_NOWRAP}>
							{#if item.qid}
								{@const selected = selection.getQ().indexOf(item.qid) !== -1}
								<button
									type="button"
									class="select-check inline"
									aria-pressed={selected}
									aria-label={ui('tooltip.select_mode', 'Select')}
									title={ui('tooltip.select_mode', 'Select')}
									onclick={(e) =>
										selection.toggleId(
											'quantity',
											item.qid,
											selection.itemName(item.qid, e.currentTarget)
										)}
								>
									<span class="box" aria-hidden="true"></span>
								</button>{' '}{/if}<Katex tex={item.symbol_latex} />{@render htmlTex(qtyDetailHtml(item))}
						</td>
						<td class={TD}>
							{#if unitLatex(item)}<Katex tex={unitLatex(item)} />{/if}{@render htmlTex(unitHtml(item))}
						</td>
					</tr>
				{/each}
			</tbody>
		</table>
	</div>
{/if}

{#if data.relations && data.relations.length}
	<div class="detail-section mb-5">
		<h3 class="mb-2 text-[1rem] tracking-[0.05em] text-text-secondary">
			{ui('detail.related', 'Related')}
		</h3>
		<div class={GRID}>
			{#each data.relations as f (f.related_id)}
				<FormulaCard
					kind="formula"
					id={f.related_id}
					latex={f.latex}
					name={f.name}
					relation={f.relation_type ? ui('relation.' + f.relation_type, f.relation_type) : ''}
				/>
			{/each}
		</div>
	</div>
{/if}

{#if data.links && data.links.length}
	<div class="detail-section mb-5">
		<h3 class="mb-2 text-[1rem] tracking-[0.05em] text-text-secondary">
			{ui('detail.links', 'Links')}
		</h3>
		<ol class="link-list list-decimal pl-[22px]">
			{#each data.links as url (url)}
				<li class="py-1 text-text-secondary">
					{#if url.startsWith('http://') || url.startsWith('https://')}
						<a
							href={url}
							target="_blank"
							rel="noopener noreferrer"
							class="break-all text-accent"
						>{url}</a>
					{:else}
						{url}
					{/if}
				</li>
			{/each}
		</ol>
	</div>
{/if}

<div
	class="modal-overlay"
	id="formula-sql-modal"
	class:open={overlays.formulaSql}
	role="dialog"
	aria-modal="true"
	aria-labelledby="formula-sql-title"
>
	<div class={MODAL_CONTENT}>
		<button
			bind:this={sqlCloseBtn}
			class={CLOSE_BTN}
			type="button"
			aria-label={ui('tooltip.close', 'Close')}
			onclick={() => (overlays.formulaSql = false)}
		>
			<Icon name="x" size={16} />
		</button>
		<div class="modal-body min-h-0 flex-1 overflow-y-auto">
			{@render sqlBlock(
				'create.formula_insert',
				'Formula INSERT',
				'formula-sql',
				data.formula_sql,
				'formula-sql-title'
			)}
			{@render sqlBlock('create.token_inserts', 'Token INSERTs', 'token-sql', data.token_sql)}
		</div>
	</div>
</div>
