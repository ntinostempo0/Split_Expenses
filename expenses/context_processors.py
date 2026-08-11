from decimal import Decimal


def pending_invites(request):
    """
    Makes a few handy bits of data available to every template:
      - nav_my_groups: groups the current user belongs to (for the navbar)
      - nav_overall_balance: sum of the user's balance across all groups
    Named `pending_invites` for historical reasons but it now carries
    general nav context.
    """
    if not request.user.is_authenticated:
        return {}

    groups = request.user.friend_groups.filter(is_archived=False).order_by('name')
    overall = Decimal('0.00')
    for group in groups:
        overall += group.user_balance(request.user)

    return {
        'nav_my_groups': groups,
        'nav_overall_balance': overall,
    }
