from rest_framework import generics, permissions
from rest_framework_simplejwt.views import TokenObtainPairView

from shipments.throttles import LoginThrottle, RegisterThrottle

from .models import User
from .serializers import MeSerializer, MyTokenSerializer, RegisterSerializer


class RegisterView(generics.CreateAPIView):
    queryset = User.objects.all()
    serializer_class = RegisterSerializer
    permission_classes = [permissions.AllowAny]
    throttle_classes = [RegisterThrottle]


class LoginView(TokenObtainPairView):
    serializer_class = MyTokenSerializer
    throttle_classes = [LoginThrottle]


class MeView(generics.RetrieveAPIView):
    """The server's view of who you are. The frontend can use it to confirm the role."""
    serializer_class = MeSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_object(self):
        return self.request.user
