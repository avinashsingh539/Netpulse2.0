import type { ReactNode } from 'react';
import { formatTimestamp } from '../../data/format';
export { formatTimestamp };
export declare function PageHeader({ title, description, action }: {
    title: string;
    description?: string;
    action?: ReactNode;
}): import("react").JSX.Element;
export declare function Panel({ title, subtitle, children, className }: {
    title?: string;
    subtitle?: string;
    children: ReactNode;
    className?: string;
}): import("react").JSX.Element;
export declare function LoadingState({ label }: {
    label?: string;
}): import("react").JSX.Element;
export declare function ErrorState({ message, onRetry }: {
    message: string;
    onRetry?: () => void;
}): import("react").JSX.Element;
export declare function EmptyState({ title, description }: {
    title: string;
    description?: string;
}): import("react").JSX.Element;
export declare function StatusBadge({ status }: {
    status: string;
}): import("react").JSX.Element;
