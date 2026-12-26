<script>
	import { ui, postJSON, serverMessage, showToast } from '$lib/core.svelte.js';
	import { tree } from '$lib/filters.svelte.js';
	import { autoGrow } from '$lib/ui.js';
	import CreateBreadcrumb from '$components/CreateBreadcrumb.svelte';
	import CreateWizard from '$components/CreateWizard.svelte';
	import CopyMenu from '$components/CopyMenu.svelte';
	import OverrideTable from '$components/OverrideTable.svelte';
	import Katex from '$components/Katex.svelte';

	const slugify = (s) =>
		String(s || '')
			.toLowerCase()
			.replace(/[^a-z0-9]+/g, '_')
			.replace(/^_+|_+$/g, '');
	const form = $state({
		nameEn: '',
		formulaId: '',
		description: '',
		links: '',
		difficulty: 2,
		equation: ''
	});
	let overrides = $state({});
	const EMPTY = { latex: '', error: '', dim: '\\varnothing' };
	let preview = $state({ ...EMPTY, variables: [] });
	let idManual = $state(false);
	let wizardEl = $state(null);
	const topic = $derived(tree.radioId || '');
	let dimOpacity = $state(1);
	const seeds = $derived(
		Object.fromEntries(
			preview.variables.map((v) => [
				v.key,
				{
					symbol: { placeholder: '' },
					name: { placeholder: ui('create.placeholder_name', 'Display name') }
				}
			])
		)
	);
	let timer = null;
	let seq = 0;
	const cleanOverrides = (src) =>
		Object.fromEntries(
			Object.entries(src || {})
				.map(([k, f]) => [
					k,
					Object.fromEntries(Object.entries(f || {}).filter(([, v]) => v))
				])
				.filter(([, f]) => Object.keys(f).length)
		);
	const fields = $derived([
		['equation', 'force = mass mul acceleration', true],
		['description', ui('create.description', 'Description'), false],
		['links', ui('create.links', 'Links (one per line)'), false]
	]);

	function updatePreview() {
		clearTimeout(timer);
		const equation = form.equation;
		if (!equation.trim()) {
			seq++;
			preview = { ...EMPTY, variables: preview.variables };
			return;
		}
		const my = ++seq;
		timer = setTimeout(async () => {
			try {
				const data = await postJSON('/api/create/preview', {
					equation,
					overrides: cleanOverrides(overrides)
				});
				if (my !== seq) return;
				const dim = data.dim_latex || '\\varnothing';
				preview = {
					latex: data.latex || '',
					error: data.error || '',
					dim,
					variables: data.variables || []
				};
				if (!data.error) dimOpacity = dim === '\\varnothing' ? 0.6 : 1;
			} catch (err) {
				if (my === seq) {
					showToast(
						serverMessage(err, ui('create.preview_failed', 'Preview failed')),
						'error'
					);
				}
			}
		}, 200);
	}
	function onOverrideInput(key, field, value) {
		const f = { ...(overrides[key] || {}), [field]: value };
		if (!value) delete f[field];
		overrides = { ...overrides, [key]: f };
		updatePreview();
	}
	const overrideValue = (key, field) => (overrides[key] || {})[field] || '';
	function insertAtCursor(text) {
		const ta = document.getElementById('equation');
		if (!ta) return;
		const { selectionStart: start, selectionEnd: end, value } = ta;
		const before = value.slice(0, start);
		const after = value.slice(end);
		const sep = (ch) => !ch || /\s/.test(ch) || '()[]'.includes(ch);
		const padL = before && !sep(before.at(-1)) ? ' ' : '';
		const padR = after && !sep(after[0]) ? ' ' : '';
		ta.setRangeText(padL + text + padR, start, end, 'end');
		if (padR) ta.setSelectionRange(ta.selectionEnd - 1, ta.selectionEnd - 1);
		ta.focus();
		form.equation = ta.value;
		updatePreview();
	}
	function onNameInput() {
		if (!idManual) form.formulaId = slugify(form.nameEn);
	}
	function onIdInput() {
		idManual = form.formulaId !== slugify(form.nameEn);
	}
	$effect(() => {
		const onInsert = (e) => insertAtCursor(e.detail);
		window.addEventListener('sf:insert-token', onInsert);
		return () => {
			window.removeEventListener('sf:insert-token', onInsert);
			clearTimeout(timer);
			seq++;
		};
	});
</script>

<svelte:head><title>{ui('create.title', 'Create Formula')}</title></svelte:head>

<form id="create-form" onsubmit={(e) => e.preventDefault()}>
	<input id="topic" type="hidden" name="topic" value={topic} />
	<input
		id="name_en"
		class="borderless-input"
		name="name_en"
		placeholder={ui('create.name', 'Formula name')}
		autocomplete="off"
		bind:value={form.nameEn}
		oninput={onNameInput}
	/>
	<input
		id="formula_id"
		class="borderless-input detail-desc"
		name="formula_id"
		placeholder={ui('create.formula_id', 'formula_id')}
		autocomplete="off"
		bind:value={form.formulaId}
		oninput={onIdInput}
	/>
	<CreateBreadcrumb onselect={(id) => tree.setRadio(id || null)} />

	<div class="detail-meta">
		<span id="dim-display" style={dimOpacity !== 1 ? 'opacity:0.6' : ''}>
			{ui('detail.dimensions', 'Dimensions')}:{' '}
			<span class="dim-latex"><Katex tex={preview.dim || '\\varnothing'} /></span>
		</span>
		<div class="diff-row">
			<span>{ui('detail.difficulty', 'Difficulty')}:</span>
			<div class="diff-sliders">
				<div class="diff-track"></div>
				<div
					class="diff-fill"
					id="diff-fill-create"
					style="width:{((form.difficulty - 1) / 9) * 100}%"
				></div>
				<input id="difficulty" name="difficulty" type="range" min="1" max="10" bind:value={form.difficulty} />
			</div>
			<span id="diff-display">{form.difficulty}/10</span>
		</div>
	</div>

	<div class="formula-box relative my-3 rounded-lg bg-bg-secondary px-10 py-5 text-center text-[1.4em]">
		<div id="formula-math" class:formula-placeholder={!preview.latex && !preview.error}>
			{#if preview.error}<span class="formula-error">{preview.error}</span>
			{:else}<Katex tex={preview.latex || 'F = ma'} display />{/if}
		</div>
		<span id="formula-tex" class="hidden">{preview.latex || 'F = ma'}</span>
		<CopyMenu />
	</div>

	{#each fields as [field, placeholder, isEq]}
		<textarea
			id={field}
			name={field}
			class="text-field auto-grow{field === 'equation' ? '' : ' mt-2'}"
			rows="2"
			{placeholder}
			spellcheck="false"
			bind:value={form[field]}
			oninput={isEq ? updatePreview : undefined}
			use:autoGrow
		></textarea>
	{/each}

	<div class="detail-section" id="var-overrides-section"><div id="var-overrides">
		<OverrideTable
			vars={preview.variables}
			{seeds}
			getVal={overrideValue}
			oninput={onOverrideInput}
		/>
	</div></div>

	<div class="detail-section">
		<button
			class="btn-primary"
			id="continue-btn"
			type="submit"
			onclick={() => wizardEl?.start()}
		>{ui('create.continue', 'Continue')}</button>
	</div>
</form>

<CreateWizard
	bind:this={wizardEl}
	{form}
	overrides={cleanOverrides(overrides)}
	variables={preview.variables}
	{topic}
/>
