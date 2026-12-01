const invitationToken = new URLSearchParams(window.location.hash.slice(1)).get("token");
if (invitationToken) {
  document.getElementById("invitation-token").value = invitationToken;
  history.replaceState(null, "", window.location.pathname);
}
