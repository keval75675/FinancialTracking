import { ReactNode } from "react";
import { ErrorState } from "../ui/ErrorState";
import { SkeletonRows } from "../ui/Skeleton";

interface Props {
	loading: boolean;
	error: string;
	/** data is on screen - it stays while reloading and when a reload fails */
	hasData: boolean;
	onRetry: () => void;
	/** what is loading, e.g. "accounts" - read by screen readers */
	label: string;
	skeleton?: ReactNode;
	children: ReactNode;
}

/** Loading skeleton / error with retry / content of one Home card. */
export function CardState({ loading, error, hasData, onRetry, label, skeleton, children }: Props) {
	if (!hasData && loading) {
		return (
			<div
				role='status'
				aria-live='polite'
			>
				<span className='sr-only'>Loading {label}…</span>
				{skeleton ?? <SkeletonRows rows={3} />}
			</div>
		);
	}
	if (!hasData && error) {
		return (
			<ErrorState
				title={`Couldn't load ${label}`}
				message={error}
				onRetry={onRetry}
				className='border-0 bg-transparent px-2 py-6'
			/>
		);
	}
	return <>{children}</>;
}

export default CardState;
