import { apiGet } from "../../lib/api";

import type { HealthResponse } from "./types";

export async function getHealth(
    signal?: AbortSignal
): Promise<HealthResponse> {
    const result = await apiGet<HealthResponse>(
        '/health/',
        signal
    )

    if(result.status !== 'ok'){
        throw new Error("Unexpected Health Response")
    }

    return result
}