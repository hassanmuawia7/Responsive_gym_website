def customer_sidebar_context(request):
    """Shared sidebar badges and subscription info for customer dashboard pages."""
    context = {
        'unread_notifications_count': 0,
        'unread_messages_count': 0,
        'current_subscription': None,
    }

    user = getattr(request, 'user', None)
    if not user or not user.is_authenticated:
        return context

    try:
        profile = user.profile
        if profile.role != 'customer' or not hasattr(profile, 'customer'):
            return context

        customer = profile.customer
        context['unread_notifications_count'] = customer.notifications.filter(is_read=False).count()
        context['unread_messages_count'] = customer.trainer_messages.filter(is_read=False).count()
        context['current_subscription'] = getattr(customer, 'subscription', None)
    except Exception:
        pass

    return context


def trainer_sidebar_context(request):
    """Shared sidebar stats for trainer dashboard pages."""
    context = {
        'total_clients': 0,
        'unread_messages_count': 0,
    }

    user = getattr(request, 'user', None)
    if not user or not user.is_authenticated:
        return context

    try:
        profile = user.profile
        if profile.role != 'trainer' or not hasattr(profile, 'trainer'):
            return context

        trainer = profile.trainer
        context['total_clients'] = trainer.assigned_customers.filter(is_active=True).count()
        context['unread_messages_count'] = trainer.sent_messages.filter(is_read=False).count()
    except Exception:
        pass

    return context
