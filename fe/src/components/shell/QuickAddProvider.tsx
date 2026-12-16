import { createContext, ReactNode, useCallback, useContext, useMemo, useState } from "react";
import API from "../../services/api";
import { notify } from "../../utils/noty";
import TransactionModal from "../transactions/TransactionModal";
import { emitTransactionsChanged, TRANSACTIONS_CHANGED_EVENT } from "../../app/events";

export type QuickAddKind = "expense" | "income" | "transfer";

interface QuickAddContextValue {
	/** opens the add-transaction dialog, optionally with the type preset */
	openQuickAdd: (kind?: QuickAddKind) => void;
}

const QuickAddContext = createContext<QuickAddContextValue>({ openQuickAdd: () => undefined });

export const useQuickAdd = () => useContext(QuickAddContext);

/** Fired after a quick-add save so open lists (Transactions, Home) can reload. */
export { TRANSACTIONS_CHANGED_EVENT };

interface MasterData {
	types: any[];
	categories: any[];
	subCategories: any[];
	accounts: any[];
}

/** type id of "Expense" / "Income" / "Transfer" (matched by name) */
const typeIdFor = (types: any[], kind?: QuickAddKind) => {
	if (!kind) return "";
	const match = types.find((t) =>
		String(t?.name || "")
			.toLowerCase()
			.includes(kind),
	);
	return match ? String(match.id) : "";
};

/**
 * One global "add transaction" for the whole app: the top-bar + button, the phone header,
 * the command menu and (later) the Home quick actions. Master data is loaded the first time.
 * Uses the existing TransactionModal until it is redesigned (step 14).
 */
export function QuickAddProvider({ children }: { children: ReactNode }) {
	const [open, setOpen] = useState(false);
	const [kind, setKind] = useState<QuickAddKind | undefined>();
	const [master, setMaster] = useState<MasterData | null>(null);

	const loadMaster = useCallback(async (): Promise<MasterData | null> => {
		if (master) return master;
		try {
			const [types, categories, subCategories, accounts] = await Promise.all([
				API.get("/master/types"),
				API.get("/master/categories"),
				API.get("/master/subcategories"),
				API.get("/master/accounts"),
			]);
			const data = { types: types.data, categories: categories.data, subCategories: subCategories.data, accounts: accounts.data };
			setMaster(data);
			return data;
		} catch {
			notify.error("Could not load categories and accounts");
			return null;
		}
	}, [master]);

	const openQuickAdd = useCallback(
		async (next?: QuickAddKind) => {
			const data = await loadMaster();
			if (!data) return;
			setKind(next);
			setOpen(true);
		},
		[loadMaster],
	);

	const initialValues = useMemo(() => (master ? { type_id: typeIdFor(master.types, kind) } : null), [master, kind]);
	const value = useMemo(() => ({ openQuickAdd }), [openQuickAdd]);

	return (
		<QuickAddContext.Provider value={value}>
			{children}
			{master && (
				<TransactionModal
					open={open}
					onClose={() => setOpen(false)}
					onSaved={emitTransactionsChanged}
					initialValues={initialValues}
					types={master.types}
					categories={master.categories}
					subCategories={master.subCategories}
					accounts={master.accounts}
				/>
			)}
		</QuickAddContext.Provider>
	);
}

export default QuickAddProvider;
