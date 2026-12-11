export function getOrders(client) {
    return client.get("/orders");
}
