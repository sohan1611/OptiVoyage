import { createContext, useContext, useEffect } from 'react';

type Inventory = {
  product: string | undefined;
  week: string | undefined;
  label: string | undefined;
};
export type AssistantInventory = Inventory & { pathname: string };

export const AssistantInventoryContext = createContext<{
  view: AssistantInventory | undefined;
  publish: (inventory: Inventory) => () => void;
} | null>(null);

/** Registers the product and travel week currently visible in a workspace view. */
export function useAssistantInventory(
  product?: string,
  week?: string,
  label?: string,
) {
  const publish = useContext(AssistantInventoryContext)?.publish;
  useEffect(() => {
    if (product || week) return publish?.({ product, week, label });
  }, [publish, product, week, label]);
}
