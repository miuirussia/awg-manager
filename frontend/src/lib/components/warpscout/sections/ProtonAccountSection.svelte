<script lang="ts">
	import { api } from '$lib/api/client';
	import { m } from '$lib/i18n';
	import { ConfirmModal } from '$lib/components/ui';
	import { notifications } from '$lib/stores/notifications';
	import { formatDate } from '$lib/utils/format';
	import type { FreeVpnState } from '../freeVpnState.svelte';
	import ProtonConnectForm from '../ProtonConnectForm.svelte';
	import WarpRouteField from '../WarpRouteField.svelte';
	import { parseGoTime, routeDisplayLabel, warpErrorMessage } from '../warpscoutUi';

	interface Props {
		st: FreeVpnState;
		/** Идёт замена аккаунта: показана плашка подключения. Вкладка по нему прячет «Серверы». */
		replacing?: boolean;
	}

	let { st, replacing = $bindable(false) }: Props = $props();

	let confirmDelete = $state(false);
	let confirmRekey = $state(false);
	let editingRoute = $state(false);

	const ws = $derived(st.ws);
	const account = $derived(ws?.proton ?? null);
	const tunnel = $derived(st.targets.find((t) => t.isProton) ?? null);
	const certExpires = $derived(account?.source === 'free' ? parseGoTime(account.certExpires) : null);
	const expired = $derived(!!certExpires && certExpires.getTime() <= Date.now());
	const routeLabel = $derived(
		routeDisplayLabel(ws?.routes ?? [], ws?.defaultWan ?? '', (ws?.config.scanInterface ?? '').trim()),
	);
	// Аккаунта не стало (удалён в другой вкладке): заменять нечего.
	$effect(() => {
		if (!account) replacing = false;
	});

	async function run(action: () => Promise<unknown>, okMessage: string | (() => string), reloadTargets = false): Promise<void> {
		st.protonBusy = true;
		try {
			await action();
			notifications.success(typeof okMessage === 'string' ? okMessage : okMessage());
			replacing = false;
			await (reloadTargets ? Promise.all([st.reload(), st.reloadTargets()]) : st.reload());
		} catch (e) {
			notifications.error(warpErrorMessage(e));
			await Promise.all([st.reload(), st.reloadTargets()]);
		} finally {
			st.protonBusy = false;
			confirmDelete = false;
			confirmRekey = false;
		}
	}

	function refresh(): void {
		const before = account?.publicKey;
		const hadTunnel = !!tunnel;
		let after: string | undefined;
		void run(
			async () => {
				after = (await api.protonRefresh()).publicKey;
			},
			() => {
				if (after === before) return m.proton_refreshed();
				return hadTunnel ? m.proton_refreshed_rekeyed() : m.proton_refreshed_new_key();
			},
			true,
		);
	}
</script>

<section class="kv-section">
	<h2 class="kv-title">{m.freevpn_proton_title()}</h2>
	<p class="kv-desc">{m.freevpn_proton_desc()}</p>

	{#if ws?.protonUnreadable}
		<p class="field-callout-warn">{m.proton_unreadable()}</p>
	{/if}

	{#if account}
		<div class="kv-row">
			<span class="kv-label">{m.freevpn_proton_row_source()}</span>
			<span class="kv-value">{account.source === 'free' ? m.proton_source_free() : m.proton_source_custom()}</span>
		</div>
		<div class="kv-row">
			<span class="kv-label">{m.freevpn_proton_row_key()}</span>
			<span class="kv-value kv-mono" title={account.publicKey}>{account.publicKey.slice(0, 10)}…</span>
		</div>
		{#if account.certExpires && certExpires}
			<div class="kv-row">
				<span class="kv-label">{m.freevpn_proton_row_cert()}</span>
				<span class="kv-value">{expired ? m.proton_cert_expired({ date: formatDate(account.certExpires) }) : formatDate(account.certExpires)}</span>
			</div>
		{/if}
		<div class="kv-row">
			<span class="kv-label">{m.freevpn_proton_row_servers()}</span>
			<span class="kv-value">{account.servers?.length ?? 0}</span>
		</div>
		{#if ws?.protonError}
			<p class="field-callout-warn" role="alert">{m.proton_renew_failed({ reason: ws.protonError })}</p>
		{:else if expired}
			<p class="field-callout-warn" role="alert">{m.proton_expired_hint()}</p>
		{/if}
		{#if account.oldKeys?.length}
			<p class="field-callout-warn" role="alert">{ws?.protonMoveError || m.proton_move_pending()}</p>
		{/if}
		{#if tunnel}
			<p class="kv-muted">{m.proton_delete_blocked({ name: tunnel.name })}</p>
		{/if}
	{/if}

	<div class="kv-row">
		<span class="kv-label">{m.freevpn_proton_row_route()}</span>
		<span class="kv-value">
			{routeLabel}
			<button type="button" class="kv-link" aria-expanded={editingRoute} onclick={() => (editingRoute = !editingRoute)}>
				{m.freevpn_proton_route_change()}
			</button>
		</span>
	</div>
	{#if editingRoute}
		<WarpRouteField {st} />
	{/if}
	<p class="kv-muted">{m.proton_route_note({ route: routeLabel })}</p>

	{#if account}
		<div class="kv-links">
			{#if account.source === 'free'}
				<button
					type="button"
					class="kv-link"
					disabled={st.protonBusy}
					onclick={refresh}
				>
					{m.freevpn_proton_refresh_link()}
				</button>
				<button type="button" class="kv-link" disabled={st.protonBusy} onclick={() => (confirmRekey = true)}>
					{m.proton_rekey()}
				</button>
			{/if}
			<button type="button" class="kv-link" disabled={st.protonBusy} onclick={() => run(() => api.protonPing(), m.proton_pinged())}>
				{m.freevpn_proton_ping_link()}
			</button>
			<button type="button" class="kv-link" disabled={st.protonBusy} onclick={() => (replacing = !replacing)}>
				{replacing ? m.freevpn_proton_replace_cancel() : m.freevpn_proton_replace_link()}
			</button>
			<button
				type="button"
				class="kv-link kv-link-danger"
				disabled={st.protonBusy || !!tunnel}
				onclick={() => (confirmDelete = true)}
			>
				{m.common_delete()}
			</button>
		</div>
	{/if}

	{#if !account || replacing}
		{#if replacing && tunnel}
			<p class="kv-muted">{m.proton_replace_tunnel({ name: tunnel.name })}</p>
		{/if}
		<ProtonConnectForm
			busy={st.protonBusy}
			onconnect={() => run(() => api.protonConnect(true), m.proton_connected(), true)}
			onimport={(confs) => run(() => api.protonImport(confs), m.proton_imported(), true)}
		/>
	{/if}
</section>

<ConfirmModal
	open={confirmRekey}
	title={m.proton_rekey_title()}
	message={m.proton_rekey_confirm()}
	secondary={tunnel ? m.proton_rekey_tunnel({ name: tunnel.name }) : undefined}
	confirmLabel={m.proton_rekey()}
	variant="primary"
	busy={st.protonBusy}
	onConfirm={() => run(() => api.protonConnect(true), m.proton_rekeyed(), true)}
	onClose={() => (confirmRekey = false)}
/>

<ConfirmModal
	open={confirmDelete}
	title={m.proton_delete_title()}
	message={m.proton_delete_confirm()}
	confirmLabel={m.common_delete()}
	variant="danger"
	busy={st.protonBusy}
	onConfirm={() => run(() => api.protonDelete(), m.proton_deleted())}
	onClose={() => (confirmDelete = false)}
/>
