import { useCallback, useEffect, useRef, useState } from "react";
import api from "../services/api";
import { notify } from "../utils/noty";

/** the message of a failed request: FastAPI `detail` (string or validation list) or the fallback */
export const apiErrorMessage = (error: any, fallback: string) => {
	const detail = error?.response?.data?.detail;
	if (typeof detail === "string") return detail;
	if (Array.isArray(detail) && detail.length > 0) return detail[0]?.msg || fallback;
	return fallback;
};

interface Options {
	/** "Account", "Category" - used in the success / error messages */
	label: string;
	/** false: wait (e.g. a tab that is not open yet) */
	enabled?: boolean;
}

export interface MasterCrud<T, F> {
	items: T[];
	loading: boolean;
	/** the list could not be loaded */
	error: string | null;
	saving: boolean;
	deleting: boolean;
	reload: () => Promise<void>;
	/** create (no id) or update; true when saved */
	save: (model: F) => Promise<boolean>;
	/** true when deleted */
	remove: (id: number) => Promise<boolean>;
}

/**
 * Load / create / update / delete of a master list (`/master/accounts`, `/master/categories`, ...):
 * keeps the list, the loading / saving flags and shows a toast for every result.
 */
export default function useMasterCrud<T extends { id: number }, F extends { id?: number }>(
	endpoint: string,
	{ label, enabled = true }: Options,
): MasterCrud<T, F> {
	const [items, setItems] = useState<T[]>([]);
	const [loading, setLoading] = useState(enabled);
	const [error, setError] = useState<string | null>(null);
	const [saving, setSaving] = useState(false);
	const [deleting, setDeleting] = useState(false);
	const alive = useRef(true);

	useEffect(() => {
		alive.current = true;
		return () => {
			alive.current = false;
		};
	}, []);

	const reload = useCallback(async () => {
		setLoading(true);
		try {
			const res = await api.get(endpoint);
			if (!alive.current) return;
			setItems(Array.isArray(res.data) ? res.data : []);
			setError(null);
		} catch (e) {
			if (!alive.current) return;
			setError(apiErrorMessage(e, `Could not load the ${label.toLowerCase()} list.`));
		} finally {
			if (alive.current) setLoading(false);
		}
	}, [endpoint, label]);

	useEffect(() => {
		if (enabled) reload();
	}, [enabled, reload]);

	const save = useCallback(
		async (model: F) => {
			setSaving(true);
			try {
				if (model.id) await api.put(`${endpoint}/${model.id}`, model);
				else await api.post(endpoint, model);
				notify.success(model.id ? `${label} updated` : `${label} added`);
				await reload();
				return true;
			} catch (e) {
				notify.error(apiErrorMessage(e, `Could not save the ${label.toLowerCase()}.`));
				return false;
			} finally {
				if (alive.current) setSaving(false);
			}
		},
		[endpoint, label, reload],
	);

	const remove = useCallback(
		async (id: number) => {
			setDeleting(true);
			try {
				await api.delete(`${endpoint}/${id}`);
				notify.success(`${label} deleted`);
				await reload();
				return true;
			} catch (e) {
				notify.error(apiErrorMessage(e, `Could not delete the ${label.toLowerCase()} - it may still be in use.`));
				return false;
			} finally {
				if (alive.current) setDeleting(false);
			}
		},
		[endpoint, label, reload],
	);

	return { items, loading, error, saving, deleting, reload, save, remove };
}
