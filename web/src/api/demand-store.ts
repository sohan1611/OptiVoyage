import { create } from 'zustand';

type DemandState = {
  destinationId: string;
  productId: string | undefined;
  driverWeek: string | undefined;
  selectDestination: (id: string, week?: string) => void;
  selectProduct: (id: string) => void;
  selectWeek: (week: string) => void;
};
export const useDemandStore = create<DemandState>((set) => ({
  destinationId: 'goa',
  productId: undefined,
  driverWeek: undefined,
  selectDestination: (destinationId, driverWeek) =>
    set({ destinationId, productId: undefined, driverWeek }),
  selectProduct: (productId) => set({ productId }),
  selectWeek: (driverWeek) => set({ driverWeek }),
}));
