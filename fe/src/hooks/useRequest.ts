import { DependencyList, useCallback, useEffect, useRef, useState } from "react";
import { getErrorMessage } from "./useBudgets";

export interface RequestState<T> {
	/** true while loading - the previous data stays until the new data arrives */
	loading: boolean;
	data: T | null;
	error: string;
	reload: () => Promise<void>;
}

/**
 * Loads data when the component mounts and again when `deps` change. Only the answer of the latest
 * request is kept (a slow old request never overwrites a newer one). Errors become a message.
 */
export function useRequest<T>(fetcher: () => Promise<T>, deps: DependencyList, errorMessage: string): RequestState<T> {
	const [state, setState] = useState<{ loading: boolean; data: T | null; error: string }>({ loading: true, data: null, error: "" });
	const latest = useRef(0);

	const load = useCallback(async () => {
		const id = ++latest.current;
		setState((prev) => ({ ...prev, loading: true, error: "" }));
		try {
			const data = await fetcher();
			if (id === latest.current) setState({ loading: false, data, error: "" });
		} catch (err) {
			console.error(err);
			if (id === latest.current) setState((prev) => ({ ...prev, loading: false, error: getErrorMessage(err, errorMessage) }));
		}
		// the caller lists what the fetcher depends on (like useEffect)
		// eslint-disable-next-line react-hooks/exhaustive-deps
	}, deps);

	useEffect(() => {
		load();
	}, [load]);

	return { ...state, reload: load };
}

export default useRequest;
