import * as React from 'react';
import { Primitive } from '@radix-ui/react-primitive';
interface PortalProviderProps {
    children?: React.ReactNode | undefined;
    /**
     * The default container for portaled content that doesn't specify its own
     * `container`. Falls back to `document.body` when `null` or `undefined`.
     */
    container: Element | DocumentFragment | null | undefined;
}
declare const PortalProvider: React.FC<PortalProviderProps>;
type PrimitiveDivProps = React.ComponentPropsWithoutRef<typeof Primitive.div>;
interface PortalProps extends PrimitiveDivProps {
    /**
     * An optional container where the portaled content should be appended.
     */
    container?: Element | DocumentFragment | null | undefined;
}
declare const Portal: React.ForwardRefExoticComponent<PortalProps & React.RefAttributes<HTMLDivElement>>;
export { Portal, PortalProvider, Portal as Root, PortalProvider as Provider, };
export type { PortalProps, PortalProviderProps };
//# sourceMappingURL=portal.d.mts.map