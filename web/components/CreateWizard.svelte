<script>
	import { getJSON, postJSON, ui, showToast, overlays } from '$lib/core.svelte.js';
	import { autoGrow, copySqlBlock, copyText } from '$lib/ui.js';
	import Icon from './Icon.svelte';
	import OverrideTable from './OverrideTable.svelte';

	let { form, overrides, variables, topic } = $props();
	let languages = $state([]);
	let repoSlug = $state('');
	let history = $state([]);
	let translations = $state({});
	let sql = $state(null);
	let issueUrl = $state('');
	let closeBtn = $state(null);

	const COPY_BTN = [
		'filter-btn ml-auto inline-flex cursor-pointer items-center justify-center',
		'rounded-sm border-0 bg-transparent p-0.5 leading-none text-text hover:bg-bg-secondary'
	].join(' ');
	const SQL_BLOCK = [
		'min-h-[60px] whitespace-pre-wrap py-4 pr-14 pl-4 font-mono text-sm',
		'text-text [overflow-wrap:anywhere]'
	].join(' ');
	const SQL_COPY = [
		'formula-copy-btn absolute top-2 right-2 inline-flex h-7 w-7 cursor-pointer',
		'items-center justify-center rounded-sm border-0 bg-bg-tertiary',
		'text-text-secondary hover:bg-border hover:text-text'
	].join(' ');
	const CONTENT = [
		'modal-content relative flex max-h-[90vh] w-full max-w-[900px] flex-col',
		'overflow-y-auto rounded-xl border border-border bg-bg p-7 shadow-lg'
	].join(' ');
	const CLOSE_BTN =
		'modal-close formula-copy-btn inline-flex items-center justify-center';
	const FIELD_BASE = [
		'w-full rounded-sm border border-border bg-bg px-2 py-1',
		'text-sm text-text transition-colors duration-[120ms]'
	].join(' ');
	const FIELD = 'text-field ' + FIELD_BASE;
	const TEXTAREA = 'text-field auto-grow ' + FIELD_BASE;
	const LANG_ROW = [
		'lang-row flex cursor-pointer items-center gap-2 rounded-sm p-1.5',
		'transition-colors duration-[120ms] hover:bg-bg-secondary'
	].join(' ');
	const MODAL_TITLE =
		'm-0 mb-3 shrink-0 text-[1.3rem] leading-[24.95px] text-text';

	const currentPage = $derived(history[history.length - 1] || null);
	const langName = (code) => {
		const l = languages.find((x) => x.code === code);
		return (l && l.name) || code;
	};
	const title = $derived.by(() => {
		const p = currentPage;
		if (!p) return '';
		if (p.kind === 'pick') {
			return ui('create.pick_languages_heading', 'Pick languages for translation');
		}
		if (p.kind === 'translate') {
			return ui('create.translate_heading', 'Translate to {lang}').replace(
				'{lang}',
				langName(p.code) + ' (' + p.code + ')'
			);
		}
		return '';
	});
	const resetFlow = () => {
		history = [];
		translations = {};
		sql = null;
		issueUrl = '';
	};
	const closeModal = () => {
		overlays.createWizard = false;
		resetFlow();
	};
	const translationOf = (code) => translations[code] || {};
	const displayName = (v) => v.name || v.id;
	const setTranslation = (code, patch) => {
		translations = {
			...translations,
			[code]: { ...translationOf(code), ...patch }
		};
	};
	const overrideSeeds = $derived.by(() =>
		variables.reduce((acc, v) => {
			acc[v.key] = {
				symbol: { placeholder: v.symbol || '' },
				name: { placeholder: displayName(v) }
			};
			return acc;
		}, {})
	);
	const trOverrideValue = (code, key, field) =>
		((translationOf(code).overrides || {})[key] || {})[field] || '';

	function setTrOverride(code, key, field, value) {
		const tr = translationOf(code);
		const ov = { ...(tr.overrides || {}) };
		const f = { ...(ov[key] || {}), [field]: value };
		if (!value) delete f[field];
		ov[key] = f;
		setTranslation(code, { overrides: ov });
	}
	export async function start() {
		const missing = [
			['nameEn', 'create.name'],
			['formulaId', 'create.formula_id'],
			['__topic', 'create.topic'],
			['equation', 'create.equation']
		]
			.filter(([id]) => !String(id === '__topic' ? topic : form[id] || '').trim())
			.map(([, key]) => ui(key, key).toLowerCase());
		if (missing.length) {
			showToast(
				ui('create.missing_required', 'Missing required fields') +
					' ' +
					missing.join(', '),
				'error'
			);
			return;
		}
		try {
			const langs = await getJSON('/api/create/languages');
			languages = langs.locales || [];
			repoSlug = langs.repo || '';
			resetFlow();
			history = [{ kind: 'pick', selected: [] }];
			overlays.createWizard = true;
		} catch (err) {
			showToast(err.message || ui('create.could_not_start', 'Could not start'), 'error');
		}
	}
	function pickToggle(code, checked) {
		const p = currentPage;
		if (!p || p.kind !== 'pick') return;
		const sel = new Set(p.selected || []);
		if (checked) sel.add(code);
		else sel.delete(code);
		p.selected = [...sel];
	}
	const nextTranslatePage = (queue) =>
		queue.length ? { kind: 'translate', code: queue[0], queue: queue.slice(1) } : { kind: 'sql' };
	function onPickContinue() {
		const p = currentPage;
		if (p && p.kind === 'pick') pushPage(nextTranslatePage(p.selected || []));
	}
	function pushPage(page) {
		history = [...history, page];
		if (page.kind === 'sql') buildSql();
	}
	const popPage = () => {
		if (history.length > 1) history = history.slice(0, -1);
	};
	async function buildSql() {
		sql = null;
		try {
			const trs = {};
			for (const [loc, tr] of Object.entries(translations)) {
				if (loc === 'en-us') continue;
				const entry = {};
				if (tr.name && tr.name.trim()) entry.name = tr.name.trim();
				if (tr.description && tr.description.trim()) {
					entry.description = tr.description.trim();
				}
				const ov = {};
				for (const [key, fields] of Object.entries(tr.overrides || {})) {
					const f = {};
					if (fields.symbol) f.symbol = fields.symbol;
					if (fields.name) f.name = fields.name;
					if (Object.keys(f).length) ov[key] = f;
				}
				if (Object.keys(ov).length) entry.overrides = ov;
				if (Object.keys(entry).length) trs[loc] = entry;
			}
			const ov = {};
			for (const [key, fields] of Object.entries(overrides || {})) {
				const f = {};
				if (fields && fields.symbol) f.symbol = fields.symbol;
				if (fields && fields.name) f.name = fields.name;
				if (Object.keys(f).length) ov[key] = f;
			}
			const links = String(form.links || '')
				.split('\n')
				.map((s) => s.trim())
				.filter(Boolean);
			sql = await postJSON('/api/create/build-sql', {
				name_en: (form.nameEn || '').trim(),
				topic: topic || '',
				difficulty: String(form.difficulty == null ? 2 : form.difficulty),
				equation: form.equation || '',
				overrides: ov,
				description: (form.description || '').trim(),
				links,
				formula_id: (form.formulaId || '').trim(),
				translations: trs
			});
			issueUrl = buildIssueUrl();
		} catch (err) {
			showToast(err.message || ui('create.parse_error', 'Parse error!'), 'error');
		}
	}
	function buildIssueUrl() {
		const r = repoSlug || 'Creeperman3000/Scifind';
		const body =
			[
				'### ' + ui('create.formula_sql', 'Formula SQL'),
				'```sql',
				sql.formula_sql || '',
				'```',
				'',
				'### ' + ui('create.token_sql', 'Token SQL'),
				'```sql',
				sql.token_sql || '',
				'```',
				''
			]
				.join('\n')
				.trimEnd() + '\n';
		const title = encodeURIComponent((form.nameEn || '').trim());
		return (
			'https://github.com/' +
			r +
			'/issues/new?title=' +
			title +
			'&labels=' +
			encodeURIComponent('formula') +
			'&body=' +
			encodeURIComponent(body)
		);
	}
	function trCopy(field, label) {
		const en = field === 'name' ? form.nameEn : form.description;
		copyText(String(en || '').trim(), label);
	}
	$effect(() => {
		if (overlays.createWizard && closeBtn) closeBtn.focus();
	});
</script>

{#snippet trField(code, field, key, fallback, value, placeholder)}
	<div class="detail-desc">
		<div class="tr-label-row flex items-center gap-1.5">
			<span>{ui(key, fallback)}</span>
			<button
				class={COPY_BTN}
				type="button"
				title={ui('create.copy_from_english', 'Copy from English')}
				onclick={() => trCopy(field, ui(key, fallback))}
			>
				<Icon name="copy" size={16} />
			</button>
		</div>
		{#if field === 'description'}
			<textarea
				data-tr-field="description"
				class={TEXTAREA}
				rows="2"
				spellcheck="false"
				placeholder={placeholder}
				use:autoGrow
				oninput={(e) => setTranslation(code, { description: e.target.value })}
			>{value}</textarea>
		{:else}
			<input
				data-tr-field="name"
				class={FIELD}
				autocomplete="off"
				placeholder={placeholder}
				value={value}
				oninput={(e) => setTranslation(code, { name: e.target.value })}
			/>
		{/if}
	</div>
{/snippet}

{#snippet sqlBlock(id, key, fallback, text)}
	<h3 class="mb-2 text-[1rem] tracking-[0.05em] text-text-secondary">{ui(key, fallback)}</h3>
	<div class="sql-block relative mb-4 rounded-lg bg-bg-secondary">
		<button
			class={SQL_COPY}
			type="button"
			title={ui('tooltip.copy', 'Copy')}
			onclick={(e) => copySqlBlock(e.currentTarget)}
		>
			<Icon name="copy" size={16} />
		</button>
		<pre id={id} class={SQL_BLOCK}>{text}</pre>
	</div>
{/snippet}

<div
	class="modal-overlay"
	id="sql-modal"
	class:open={overlays.createWizard}
	role="dialog"
	aria-modal="true"
	aria-labelledby="modal-title"
>
	<div class={CONTENT}>
		<button
			bind:this={closeBtn}
			class={CLOSE_BTN}
			type="button"
			aria-label={ui('tooltip.close', 'Close')}
			onclick={closeModal}
		>
			<Icon name="x" size={16} />
		</button>
		<h2 id="modal-title" class={MODAL_TITLE} style={title ? '' : 'display:none'}>{title}</h2>
		<div
			id="modal-step"
			class="min-h-0 flex-1 overflow-y-auto"
			data-kind={currentPage ? currentPage.kind : ''}
		>
			{#if currentPage && currentPage.kind === 'pick'}
				<p class="detail-desc">{ui('create.pick_languages_hint', 'English is always included.')}</p>
				<div class="lang-picker flex flex-col gap-1 py-1" id="lang-picker">
					{#each languages as lang (lang.code)}
						{@const isEn = lang.code === 'en-us'}
						<label
							class={LANG_ROW}
							for={'lang-' + lang.code}
						>
							<input
								type="checkbox"
								id={'lang-' + lang.code}
								checked={isEn || (currentPage.selected || []).indexOf(lang.code) !== -1}
								disabled={isEn}
								onchange={(e) => pickToggle(lang.code, e.target.checked)}
							/>
							<span class="lang-cb"></span>
							<span class="lang-name">{lang.name}</span>
							<span class="lang-code ml-1 text-[0.85em] text-text-secondary">({lang.code})</span>
						</label>
					{/each}
				</div>
			{:else if currentPage && currentPage.kind === 'translate'}
				{@const code = currentPage.code}
				{@const prior = translationOf(code)}
				<div class="translate-form flex flex-col gap-3">
					{@render trField(code, 'name', 'create.name', 'Formula name', prior.name || '', (form.nameEn || '').trim())}
					{@render trField(
						code,
						'description',
						'create.description',
						'Description',
						prior.description || '',
						(form.description || '').trim()
					)}
					{#if variables.length}
						<OverrideTable
							vars={variables}
							minRows={0}
							seeds={overrideSeeds}
							getVal={(key, field) => trOverrideValue(code, key, field)}
							oninput={(key, field, value) => setTrOverride(code, key, field, value)}
						/>
					{/if}
				</div>
			{:else if currentPage && currentPage.kind === 'sql'}
				{#if sql}
					{@render sqlBlock('formula-sql', 'create.formula_insert', 'Formula INSERT', sql.formula_sql)}
					{@render sqlBlock('token-sql', 'create.token_inserts', 'Token INSERTs', sql.token_sql)}
				{:else}
					<p class="detail-desc">{ui('create.parse_error', 'Parse error!')}</p>
				{/if}
			{/if}
		</div>
		<div class="modal-footer shrink-0" id="modal-footer">
			<div class="modal-actions flex items-center justify-end gap-2" id="modal-actions">
				{#if currentPage && currentPage.kind === 'pick'}
					<button class="btn-primary btn-sm" type="button" onclick={onPickContinue}>
						{ui('create.continue', 'Continue')}
					</button>
				{:else if currentPage && currentPage.kind === 'translate'}
					<button class="btn-ghost btn-sm" type="button" onclick={popPage}>{ui('create.back', 'Back')}</button>
					<button
						class="btn-primary btn-sm"
						type="button"
						onclick={() => pushPage(nextTranslatePage(currentPage.queue))}
					>
						{ui('create.continue', 'Continue')}
					</button>
				{:else if currentPage && currentPage.kind === 'sql'}
					{#if sql}
						<button class="btn-ghost btn-sm" type="button" onclick={popPage}>{ui('create.back', 'Back')}</button>
						<a
							class="btn-primary btn-sm no-underline hover:no-underline"
							id="open-issue-link"
							target="_blank"
							rel="noopener noreferrer"
							href={issueUrl}
						>
							{ui('create.translate_open_issue', 'Open GitHub issue')}
						</a>
					{/if}
				{/if}
			</div>
		</div>
	</div>
</div>
