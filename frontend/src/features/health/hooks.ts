import { useQuery } from "@tanstack/react-query";
import { getHealth } from "./api";

export function useHealth(){
    return useQuery({
        queryKey: ['health'],
        queryFn: ({signal}) => getHealth(signal),
        staleTime: 10_000,
        refetchInterval: 30_000,
        retry: 1
    })
}