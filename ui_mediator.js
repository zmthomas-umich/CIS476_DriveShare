class UIMediator {
  constructor() {
    this.notificationComponents = new Map();
  }
  // Registers a component with its associated event handlers.
  register(component, handlers) {
    this.notificationComponents.set(component, handlers);
  }
  //notifies all registered components of a specific event, passing along any relevant payload data.
  notify(event, payload = {}) {
    for (const handlers of this.notificationComponents.values()) {
      const handler = handlers[event];
      if (handler) handler(payload);
    }
  }
  // Updates the notifications for a specific dashboard and notifies all registered components of the change.
  updateNotifications(dashboard) {
    this.notify("dashboardChanged", { dashboard });
  }
// Dispatches an event to all registered components and returns true if any component handled the event.
  async dispatch(event, payload = {}) {
    for (const handlers of this.notificationComponents.values()) {
      const handler = handlers[event];
      if (handler) {
        const handled = await handler(payload);
        if (handled) return true;
      }
    }
    return false;
  }
  // Marks all notifications as read by calling the API
  async markNotificationsRead(api, refreshDashboard, toast) {
    await api("notifications/read", {});
    await refreshDashboard();
    toast("Notifications marked as read.");
  }
}

window.uiMediator = new UIMediator();
