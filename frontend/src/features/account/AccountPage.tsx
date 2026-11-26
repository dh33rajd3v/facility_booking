import { Link } from "react-router-dom";
import { useAuth } from "../../auth/AuthContext";
import { CATEGORY_LABELS } from "../../utils/format";
import "../../styles/account.css";

/** Who you are and which rate your requests use. */
export function AccountPage() {
  const { user } = useAuth();
  if (!user) return null;

  return (
    <section className="page page--narrow" aria-labelledby="account-heading">
      <div className="panel">
        <h1 id="account-heading">Your account</h1>
        <dl className="account-details">
          <dt>Name</dt>
          <dd>{user.name}</dd>
          <dt>Email</dt>
          <dd>{user.email}</dd>
          <dt>Rate category</dt>
          <dd>{user.rate_category ? CATEGORY_LABELS[user.rate_category] : "Not chosen yet"}</dd>
        </dl>
        {user.is_iit ? (
          <p className="muted">IIT Ropar accounts always use the IIT rate.</p>
        ) : (
          <>
            {user.rate_category === "GOVT" && (
              <p className="muted">
                Each request at the Govt./PSU rate needs a proof document, which Facilities checks before forwarding
                it.
              </p>
            )}
            <p>
              <Link to="/profile/category" className="button button--secondary">
                Change category
              </Link>
            </p>
          </>
        )}
      </div>
    </section>
  );
}
