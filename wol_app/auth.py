from django.contrib.auth.backends import ModelBackend


def is_guest(user):
    return user.get_username().casefold() == "guest"


class OperatorBackend(ModelBackend):
    def user_can_authenticate(self, user):
        # Covers both password authentication and session restoration.
        return super().user_can_authenticate(user) and not is_guest(user)
