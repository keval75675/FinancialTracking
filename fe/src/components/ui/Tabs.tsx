import { ReactNode } from "react";
import * as TabsPrimitive from "@radix-ui/react-tabs";
import { cn } from "../../lib/cn";

export const Tabs = TabsPrimitive.Root;

/** Underline tab bar (page sections). Scrolls horizontally on phones. */
export function TabsList({ className, children, ...rest }: TabsPrimitive.TabsListProps) {
	return (
		<TabsPrimitive.List
			className={cn("scrollbar-none -mb-px flex gap-1 overflow-x-auto border-b border-border", className)}
			{...rest}
		>
			{children}
		</TabsPrimitive.List>
	);
}

interface TriggerProps extends TabsPrimitive.TabsTriggerProps {
	count?: number;
	icon?: ReactNode;
}

export function TabsTrigger({ className, children, count, icon, ...rest }: TriggerProps) {
	return (
		<TabsPrimitive.Trigger
			className={cn(
				"group -mb-px inline-flex shrink-0 items-center gap-2 whitespace-nowrap border-b-[3px] border-transparent px-3 pb-3 pt-2 text-sm font-semibold text-muted transition",
				"hover:text-fg data-[state=active]:border-primary data-[state=active]:text-primary",
				"focus-visible:outline focus-visible:outline-2 focus-visible:outline-primary",
				className,
			)}
			{...rest}
		>
			{icon}
			{children}
			{count !== undefined && (
				<span className='num rounded-md bg-surface-2 px-1.5 text-[11px] font-semibold text-subtle group-data-[state=active]:bg-primary/10 group-data-[state=active]:text-primary'>
					{count}
				</span>
			)}
		</TabsPrimitive.Trigger>
	);
}

export function TabsContent({ className, ...rest }: TabsPrimitive.TabsContentProps) {
	return (
		<TabsPrimitive.Content
			className={cn("pt-5 focus-visible:outline-none", className)}
			{...rest}
		/>
	);
}
