def navigation_badges(request):
    """Provide Hire Cart item count across all templates."""
    cart = request.session.get('hire_cart', {})
    return {
        'cart_count': len(cart),
    }
