import { ReactNode } from "react";
import { cn } from "../../lib/cn";
import { OverlapContent } from "../hero/OverlapContent";
import { PageHero, PageHeroProps } from "./PageHero";
import { useShell } from "./ShellContext";

interface Props extends Omit<PageHeroProps, "children"> {
	/** extra band content under the title (search box) - desktop */
	heroContent?: ReactNode;
	children: ReactNode;
	/** e.g. "max-w-6xl mx-auto" */
	contentClassName?: string;
}

/**
 * A redesigned page: the hero (gradient band with title, key numbers and buttons; compact header on
 * phones) and the page content overlapping its bottom edge. Used with `hero: "page"` in APP_ROUTES.
 */
export function PageLayout({ heroContent, children, contentClassName, overlap = "md", ...hero }: Props) {
	const { isDesktop } = useShell();
	return (
		<>
			<PageHero
				overlap={overlap}
				{...hero}
			>
				{heroContent}
			</PageHero>
			{overlap === "none" ? (
				<div className={cn("px-4 pb-10 pt-5 md:px-10", contentClassName)}>{children}</div>
			) : (
				<OverlapContent
					amount={overlap}
					className={cn(!isDesktop && "mt-4", contentClassName)}
				>
					{children}
				</OverlapContent>
			)}
		</>
	);
}

export default PageLayout;
