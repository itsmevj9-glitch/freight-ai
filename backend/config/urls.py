from django.contrib import admin
from django.urls import include, path
from rest_framework.routers import DefaultRouter
from rest_framework_simplejwt.views import TokenRefreshView

from accounts.views import LoginView, MeView, RegisterView
from shipments.booking_views import (BookingRequestViewSet, CargoCategoryViewSet, RouteNetworkView,
                                     RouteSearchView)
from shipments.messaging_views import AnnouncementView, ConversationViewSet
from shipments.payment_views import InvoiceViewSet, PaymentViewSet, PaymentWebhookView
from shipments.views import DashboardView, NotificationViewSet, ShipmentViewSet

router = DefaultRouter()
router.register('shipments', ShipmentViewSet, basename='shipment')
router.register('notifications', NotificationViewSet, basename='notification')
router.register('bookings', BookingRequestViewSet, basename='booking')
router.register('conversations', ConversationViewSet, basename='conversation')
router.register('invoices', InvoiceViewSet, basename='invoice')
router.register('payments', PaymentViewSet, basename='payment')
router.register('cargo-categories', CargoCategoryViewSet, basename='cargo-category')

urlpatterns = [
    path('admin/', admin.site.urls),
    path('api/register/', RegisterView.as_view()),
    path('api/login/', LoginView.as_view()),
    path('api/token/refresh/', TokenRefreshView.as_view()),
    path('api/me/', MeView.as_view()),
    path('api/dashboard/', DashboardView.as_view()),
    path('api/payments/webhook/', PaymentWebhookView.as_view()),
    path('api/announcements/', AnnouncementView.as_view()),
    path('api/routes/search/', RouteSearchView.as_view()),
    path('api/routes/network/', RouteNetworkView.as_view()),
    path('api/', include(router.urls)),
]
