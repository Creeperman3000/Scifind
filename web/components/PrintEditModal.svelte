<script>
	import { tick } from 'svelte';
	import { print } from '$lib/print.svelte.js';
	import { selection, ID_RE } from '$lib/selection.svelte.js';
	import { ui, postJSON, showToast } from '$lib/core.svelte.js';
	import { growTextarea } from '$lib/ui.js';
	import Icon from './Icon.svelte';
	import OverrideTable from './OverrideTable.svelte';

	let el;
	let eqTa = $state(null);
	let parseTimer = null;
	let parseSeq = 0;
	let fId = $state('');
	let fName = $state('');
	let fEquation = $state('');
	let fSymbol = $state('');
	let fUnit = $state('');
	let variables = $state([]);
	let parseError = $state('');
	let overrideKeys = $state('');

	const OVERLAY = 'modal-overlay';
	const CONTENT = [
		'modal-content relative flex max-h-[90vh] w-full max-w-[900px] flex-col',
		'overflow-y-auto rounded-xl border border-border bg-bg p-7 shadow-lg'
	].join(' ');
	const CLOSE_BTN = 'modal-close formula-copy-btn inline-flex items-center justify-center';
	const FIELD = 'text-field';
	const LABEL_ROW = 'tr-label-row flex items-center gap-1.5';
	const ACTION_CLS = { ghost: 'btn-ghost', primary: 'btn-primary' };

	$effect(() => {
		const e = print.edit;
		clearTimeout(parseTimer);
		parseTimer = null;
		const seq = ++parseSeq;
		if (!e) return;
		fId = '';
		if (e.kind === 'f') {
			fName = e.name || '';
			fEquation = e.equation || '';
			variables = e.variables || [];
			parseError = '';
			overrideKeys = '';
			tick().then(() => {
				if (parseSeq === seq) runParse();
			});
			const raf = requestAnimationFrame(() => growTextarea(eqTa));
			return () => cancelAnimationFrame(raf);
		} else {
			fName = e.name || '';
			fSymbol = e.symbol || '';
			fUnit = e.unit || '';
		}
	});
	function syncOverrideTable(vars) {
		const keys = (vars || []).map((v) => v.key).join(',');
		if (keys === overrideKeys) return;
		overrideKeys = keys;
		variables = vars || [];
	}
	function collectOverrides() {
		const out = {};
		el?.querySelectorAll('input[data-key]').forEach((inp) => {
			const key = inp.getAttribute('data-key');
			const field = inp.getAttribute('data-field');
			if (!key || !field || !inp.value) return;
			(out[key] = out[key] || {})[field] = inp.value;
		});
		return out;
	}
	function onOverrideInput(key, field, value) {
		const prop = field === 'symbol' ? 'symbol_overwrite' : 'name_overwrite';
		variables = variables.map((v) => (v.key === key ? { ...v, [prop]: value } : v));
		scheduleParse();
	}
	const overrideSeeds = $derived.by(() => {
		const seeds = {};
		for (const v of variables) {
			seeds[v.key] = {
				symbol: { placeholder: v.symbol || '' },
				name: { placeholder: v.name || v.id || '' }
			};
		}
		return seeds;
	});
	function runParse(after) {
		const e = print.edit;
		if (!e || e.kind !== 'f') {
			if (after) after(null);
			return;
		}
		const equation = fEquation || '';
		if (!equation.trim()) {
			if (after) after(null);
			return;
		}
		const mySeq = ++parseSeq;
		postJSON('/api/formula-parse', { equation, overrides: collectOverrides() })
			.then((data) => {
				if (!print.edit || mySeq !== parseSeq) return;
				parseError = '';
				syncOverrideTable(data.variables || []);
				if (after) after(data);
			})
			.catch((err) => {
				if (!print.edit || mySeq !== parseSeq) return;
				parseError = (err && err.message) || 'error';
				if (after) after(null);
			});
	}
	function scheduleParse() {
		const e = print.edit;
		if (!e || e.kind !== 'f') return;
		if (parseTimer) clearTimeout(parseTimer);
		parseTimer = setTimeout(() => {
			parseTimer = null;
			runParse();
		}, 300);
	}
	function onEquationInput() {
		growTextarea(eqTa);
		scheduleParse();
	}
	function editActions() {
		const e = print.edit;
		if (!e) return [];
		const actions = [];
		if (!e.isNew) {
			const custom = e.kind === 'f' ? selection.isCustomF(e.id) : selection.isCustomQ(e.id);
			const snap = e.kind === 'f' ? selection.store.f[e.id] : selection.store.q[e.id];
			if (custom || snap) {
				actions.push({
					id: 'pe-remove',
					label: ui(custom ? 'print.remove' : 'print.revert', custom ? 'Remove' : 'Revert'),
					cls: ACTION_CLS.ghost,
					fn: () => print.removeEdit()
				});
			}
		}
		actions.push({
			id: 'pe-cancel',
			label: ui('print.cancel', 'Cancel'),
			cls: ACTION_CLS.ghost,
			fn: () => print.closeEdit()
		});
		actions.push({
			id: 'pe-apply',
			label: ui('print.apply', 'Apply'),
			cls: ACTION_CLS.primary,
			fn: applyEdit
		});
		return actions;
	}
	const badId = () => showToast(ui('print.custom_id', 'Custom ID') + ': a-z 0-9 _ . -', 'error');
	function applyFormula() {
		const e = print.edit;
		const id = (e.id || fId || '').trim();
		const name = (fName || '').trim();
		const equation = (fEquation || '').trim();
		if (!ID_RE.test(id || '')) {
			badId();
			return;
		}
		if (!equation) {
			showToast(ui('print.custom_invalid', 'Invalid formula'), 'error');
			return;
		}
		runParse((data) => {
			if (!data || !data.tokens) {
				showToast(parseError || ui('print.custom_invalid', 'Invalid formula'), 'error');
				return;
			}
			const oldId = e.id;
			const snapF = { n: name || id, t: data.tokens, e: equation };
			selection
				.applySnapWithMint('f', id, snapF, oldId)
				.then(() => print.closeEdit())
				.catch(() => {});
		});
	}
	function applyQuantity() {
		const e = print.edit;
		const id = (e.id || fId || '').trim();
		const name = (fName || '').trim();
		const symbol = (fSymbol || '').trim().slice(0, 100);
		const unit = (fUnit || '').trim().slice(0, 200);
		if (!ID_RE.test(id || '')) {
			badId();
			return;
		}
		const snap = {};
		if (name || id) snap.n = name || id;
		if (symbol) snap.s = symbol;
		if (unit) snap.u = unit;
		if (!Object.keys(snap).length) {
			showToast(ui('print.custom_invalid', 'Invalid quantity'), 'error');
			return;
		}
		const oldId = e.id;
		selection
			.applySnapWithMint('q', id, snap, oldId)
			.then(() => print.closeEdit())
			.catch(() => {});
	}
	function applyEdit() {
		const e = print.edit;
		if (e) e.kind === 'f' ? applyFormula() : applyQuantity();
	}
	function onOverlayClick(ev) {
		if (ev.target === el) print.closeEdit();
	}
	function onOverlayKeydown(e) {
		if (e.key === 'Escape') {
			e.stopPropagation();
			print.closeEdit();
		}
	}
	const overrideValue = (key, field) => {
		const v = variables.find((x) => x.key === key);
		return field === 'symbol' ? v?.symbol_overwrite || '' : v?.name_overwrite || '';
	};
</script>

<div
	class={OVERLAY}
	id="print-edit-modal"
	class:open={!!print.edit}
	role="dialog"
	aria-modal="true"
	aria-labelledby="print-edit-title"
	tabindex="-1"
	bind:this={el}
	onclick={onOverlayClick}
	onkeydown={onOverlayKeydown}
>
	{#if print.edit}
		{@const e = print.edit}
		<div class={CONTENT}>
			<button
				class={CLOSE_BTN}
				type="button"
				aria-label={ui('tooltip.close', 'Close')}
				onclick={() => print.closeEdit()}
			>
				<Icon name="x" size={16} />
			</button>
			<h2 id="print-edit-title" class="mb-4 text-[1.3rem] leading-[24.95px] min-h-[24.95px] text-text">
				{e.isNew
					? e.kind === 'f'
						? ui('print.new_formula', 'New formula')
						: ui('print.new_quantity', 'New quantity')
					: (e.kind === 'f'
							? ui('print.edit_formula', 'Edit formula')
							: ui('print.edit_quantity', 'Edit quantity')) +
						': ' +
						e.id}
			</h2>
			<div class="modal-body min-h-0 flex-1 overflow-y-auto" id="print-edit-body">
				<div class="translate-form flex flex-col gap-3">
					{#if e.kind === 'f'}
						{#if e.isNew}
							<div class="detail-desc">
								<div class={LABEL_ROW}><span>{ui('print.custom_id', 'ID')}</span></div>
								<input id="pe-id" class={FIELD} autocomplete="off" spellcheck="false" bind:value={fId} />
							</div>
						{/if}
						<div class="detail-desc">
							<div class={LABEL_ROW}><span>{ui('create.name', 'Name')}</span></div>
							<input id="pe-name" class={FIELD} autocomplete="off" spellcheck="false" bind:value={fName} />
						</div>
						<div class="detail-desc">
							<div class={LABEL_ROW}><span>{ui('create.equation', 'Equation')}</span></div>
							<textarea
								id="pe-equation"
								class="text-field auto-grow"
								rows="2"
								spellcheck="false"
								autocomplete="off"
								bind:this={eqTa}
								bind:value={fEquation}
								oninput={onEquationInput}
							></textarea>
						</div>
						<div id="pe-overrides" data-keys={overrideKeys}>
							{#if variables.length}
								<OverrideTable
									vars={variables}
									seeds={overrideSeeds}
									minRows={0}
									showOccurrences={false}
									getVal={overrideValue}
									oninput={onOverrideInput}
								/>
							{/if}
						</div>
					{:else}
						{#if e.isNew}
							<div class="detail-desc">
								<div class={LABEL_ROW}><span>{ui('print.custom_id', 'ID')}</span></div>
								<input id="pe-id" class={FIELD} autocomplete="off" spellcheck="false" bind:value={fId} />
							</div>
						{/if}
						<div class="detail-desc">
							<div class={LABEL_ROW}><span>{ui('print.name', 'Name')}</span></div>
							<input id="pe-name" class={FIELD} autocomplete="off" spellcheck="false" bind:value={fName} />
						</div>
						<div class="detail-desc">
							<div class={LABEL_ROW}><span>{ui('print.symbol', 'Symbol')}</span></div>
							<input id="pe-symbol" class={FIELD} autocomplete="off" spellcheck="false" bind:value={fSymbol} />
						</div>
						<div class="detail-desc">
							<div class={LABEL_ROW}><span>{ui('print.unit', 'Unit')}</span></div>
							<input id="pe-unit" class={FIELD} autocomplete="off" spellcheck="false" bind:value={fUnit} />
						</div>
					{/if}
				</div>
			</div>
			<div class="modal-footer shrink-0">
				<div class="modal-actions flex items-center justify-end gap-2" id="print-edit-actions">
					{#each editActions() as act (act.id)}
						<button
							type="button"
							class="{act.cls} btn-sm"
							id={act.id}
							onclick={act.fn}
						>{act.label}</button>
					{/each}
				</div>
			</div>
		</div>
	{/if}
</div>
