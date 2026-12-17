"use client";
var __defProp = Object.defineProperty;
var __name = (target, value) => __defProp(target, "name", { value, configurable: true });

// src/portal.tsx
import * as React from "react";
import * as ReactDOM from "react-dom";
import { Primitive } from "@radix-ui/react-primitive";
import { useLayoutEffect } from "@radix-ui/react-use-layout-effect";
import { jsx } from "react/jsx-runtime";
var PortalContext = React.createContext(null);
var PortalProvider = /* @__PURE__ */ __name(({ container, children }) => {
  return /* @__PURE__ */ jsx(PortalContext.Provider, { value: container || null, children });
}, "PortalProvider");
var Portal = /* @__PURE__ */ React.forwardRef(
  /* @__PURE__ */ __name(function Portal2(props, forwardedRef) {
    const { container: containerProp, ...portalProps } = props;
    const contextContainer = React.useContext(PortalContext);
    const isHydrated = useIsHydrated();
    if (!isHydrated) {
      return null;
    }
    const container = containerProp || contextContainer || globalThis?.document?.body || null;
    return container ? ReactDOM.createPortal(/* @__PURE__ */ jsx(Primitive.div, { ...portalProps, ref: forwardedRef }), container) : null;
  }, "Portal")
);
var useSyncExternalStore = React[" useSyncExternalStore ".trim().toString()];
function subscribe() {
  return () => {
  };
}
__name(subscribe, "subscribe");
function useIsHydratedModern() {
  return useSyncExternalStore(
    subscribe,
    () => true,
    () => false
  );
}
__name(useIsHydratedModern, "useIsHydratedModern");
function useIsHydratedLegacy() {
  const [isHydrated, setIsHydrated] = React.useState(false);
  useLayoutEffect(() => setIsHydrated(true), []);
  return isHydrated;
}
__name(useIsHydratedLegacy, "useIsHydratedLegacy");
var useIsHydrated = typeof useSyncExternalStore === "function" ? useIsHydratedModern : useIsHydratedLegacy;
export {
  Portal,
  PortalProvider,
  PortalProvider as Provider,
  Portal as Root
};
//# sourceMappingURL=index.mjs.map
